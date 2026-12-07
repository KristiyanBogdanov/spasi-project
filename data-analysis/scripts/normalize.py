#!/usr/bin/env python3
"""Offline step 2: identity, geography, sport and federation normalisation.

Inputs : data/processed/private/{active_long,deleted_long}.parquet, snapshots.csv, EKATTE archives
Outputs: reports/tables/{geography_mapping,geo_coverage,sport_mapping,federation_mapping,
         prefix_federation_contingency,prefix_summary,identity_quality,identity_stability,
         deletion_match_summary,normalization_effect}.csv
         reports/private/match_review.csv
         data/processed/private/{active_enriched,deleted_enriched,deletion_records,registration_history}.parquet
"""
import difflib
from collections import Counter

import pandas as pd

import _bootstrap  # noqa: F401
from sportatlas.common import NSI_RAW, PROCESSED_PRIVATE, REPORTS_PRIVATE, TABLES_DIR, ensure_dirs, load_config
from sportatlas.geo import load_ekatte, match_location, match_seat_only
from sportatlas.identity import (RULES_VERSION, build_registration_history, deletion_date_quality, is_placeholder_regno,
                                 match_deletion_records, name_key, name_similarity, resolve_legal_entities)

MAPPING_VERSION = "mapping-1.0"


def label_mapping(df: pd.DataFrame, column: str, seq: pd.Series, labels: pd.Series, kind: str) -> pd.DataFrame:
    """Versioned mapping of raw labels per registry prefix.

    canonical = the label used by the prefix in the latest snapshot where the prefix occurs.
    A label seen in a single snapshot on at most 2 rows is an anomaly and is kept as stated.
    """
    d = df[df["regno_valid"]].assign(seq=df["snapshot_id"].map(seq))
    g = (d.groupby(["prefix", column]).agg(rows=("seq", "size"), n_snapshots=("seq", "nunique"),
                                            first_seq=("seq", "min"), last_seq=("seq", "max")).reset_index())
    rows = []
    for prefix, grp in g.groupby("prefix"):
        nonempty = grp[grp[column] != ""]
        regular = nonempty[~((nonempty["n_snapshots"] == 1) & (nonempty["rows"] <= 2) & (len(nonempty) > 1))]
        if regular.empty:
            regular = nonempty
        canon = regular.sort_values(["last_seq", "rows"]).iloc[-1][column] if len(regular) else ""
        for r in grp.itertuples(index=False):
            raw = getattr(r, column)
            if raw == "":
                rule, target, conf = "empty_filled_from_prefix", canon, "medium"
            elif raw == canon:
                rule, target, conf = "exact", canon, "high"
            elif r.n_snapshots == 1 and r.rows <= 2:
                rule, target, conf = "anomaly_kept_as_stated", raw, "low"
            else:
                sim = difflib.SequenceMatcher(None, name_key(raw), name_key(canon)).ratio()
                if kind == "federation":
                    rule = "spelling_variant" if sim >= 0.85 else "renamed_within_prefix"
                else:
                    rule = "relabelled_within_prefix"
                target, conf = canon, "high" if sim >= 0.85 else "medium"
            rows.append({"prefix": prefix, "raw_value": raw, "canonical_value": target, "rule": rule,
                         "confidence": conf, "valid_from": labels[r.first_seq], "valid_to": labels[r.last_seq],
                         "n_snapshots": r.n_snapshots, "rows_total": r.rows, "mapping_version": MAPPING_VERSION})
    return pd.DataFrame(rows)


def main() -> int:
    ensure_dirs()
    cfg = load_config()
    active = pd.read_parquet(PROCESSED_PRIVATE / "active_long.parquet")
    deleted = pd.read_parquet(PROCESSED_PRIVATE / "deleted_long.parquet")
    snaps = pd.read_csv(PROCESSED_PRIVATE / "snapshots.csv", dtype={"resource_id": str})
    a_snaps = snaps[snaps["kind"] == "active"].sort_values("sort_date").reset_index(drop=True)
    a_snaps["aseq"] = range(len(a_snaps))
    seq = a_snaps.set_index("snapshot_id")["aseq"]
    labels = a_snaps["snapshot_label"]

    # ---------- sport & federation mappings ----------
    sport_map = label_mapping(active, "sport", seq, labels, "sport")
    fed_map = label_mapping(active, "federation_name", seq, labels, "federation")
    s_lookup = {(r.prefix, r.raw_value): r.canonical_value for r in sport_map.itertuples()}
    f_lookup = {(r.prefix, r.raw_value): r.canonical_value for r in fed_map.itertuples()}
    active["sport_canonical"] = [s_lookup.get((p, s), s) for p, s in zip(active["prefix"], active["sport"])]
    active["federation_canonical"] = [f_lookup.get((p, f), f) for p, f in zip(active["prefix"], active["federation_name"])]
    active["sport_rule"] = [next(iter(sport_map[(sport_map.prefix == p) & (sport_map.raw_value == s)]["rule"]), "no_prefix")
                            if False else "" for p, s in zip(active["prefix"], active["sport"])]
    rule_lookup = {(r.prefix, r.raw_value): r.rule for r in sport_map.itertuples()}
    active["sport_rule"] = [rule_lookup.get((p, s), "no_valid_prefix") for p, s in zip(active["prefix"], active["sport"])]
    frule_lookup = {(r.prefix, r.raw_value): r.rule for r in fed_map.itertuples()}
    active["federation_rule"] = [frule_lookup.get((p, f), "no_valid_prefix") for p, f in zip(active["prefix"], active["federation_name"])]
    # canonical federation names shared by several prefixes (re-licensed federations) are kept apart by code
    fed_prefixes = fed_map[fed_map["rule"] != "anomaly_kept_as_stated"].groupby("canonical_value")["prefix"].agg(lambda s: "|".join(sorted(set(s))))
    fed_map["prefixes_sharing_canonical_name"] = fed_map["canonical_value"].map(fed_prefixes)
    sport_prefixes = sport_map[sport_map["rule"] != "anomaly_kept_as_stated"].groupby("canonical_value")["prefix"].agg(lambda s: "|".join(sorted(set(s))))
    sport_map["prefixes_sharing_canonical_value"] = sport_map["canonical_value"].map(sport_prefixes)
    sport_map.to_csv(TABLES_DIR / "sport_mapping.csv", index=False)
    fed_map.to_csv(TABLES_DIR / "federation_mapping.csv", index=False)
    # deleted lists: raw label -> canonical when the raw label maps to exactly one canonical value
    raw_to_canon = sport_map[sport_map["raw_value"] != ""].groupby("raw_value")["canonical_value"].agg(lambda s: sorted(set(s)))
    raw_to_canon = raw_to_canon[raw_to_canon.map(len) == 1].map(lambda v: v[0])
    deleted["sport_canonical"] = deleted["sport"].map(raw_to_canon).fillna(deleted["sport"])

    # contingency prefix x federation label per snapshot
    cont = (active.groupby(["snapshot_id", "prefix", "federation_name"], dropna=False).size().reset_index(name="rows"))
    cont.to_csv(TABLES_DIR / "prefix_federation_contingency.csv", index=False)
    lab = dict(zip(a_snaps["snapshot_id"], a_snaps["snapshot_label"]))
    v = active[active["regno_valid"]].assign(seq=active["snapshot_id"].map(seq))
    ps = v.groupby("prefix").agg(
        federation_canonical=("federation_canonical", lambda s: s.mode().iloc[0]),
        sport_canonical=("sport_canonical", lambda s: s.mode().iloc[0]),
        n_federation_labels=("federation_name", "nunique"), n_sport_labels=("sport", lambda s: s[s != ""].nunique()),
        first_seen=("seq", "min"), last_seen=("seq", "max"), rows_total=("seq", "size")).reset_index()
    latest_id = a_snaps["snapshot_id"].iloc[-1]
    ps["rows_latest"] = ps["prefix"].map(active[active["snapshot_id"] == latest_id].groupby("prefix").size()).fillna(0).astype(int)
    ps["first_seen"], ps["last_seen"] = ps["first_seen"].map(labels), ps["last_seen"].map(labels)
    ps.to_csv(TABLES_DIR / "prefix_summary.csv", index=False)

    # ---------- legal entities ----------
    active = resolve_legal_entities(active)

    # ---------- geography ----------
    arch = sorted(NSI_RAW.glob("ekatte_archive_*.zip"))
    ek = load_ekatte(arch[-1], arch[:-1])
    triples = active[["seat", "municipality", "district"]].drop_duplicates().reset_index(drop=True)
    matched = pd.DataFrame([match_location(ek, *t) for t in triples.itertuples(index=False)])
    geo = pd.concat([triples, matched], axis=1)
    active = active.merge(geo, on=["seat", "municipality", "district"], how="left")
    stats = (active.assign(seq=active["snapshot_id"].map(seq)).groupby(["seat", "municipality", "district"])
             .agg(rows_total=("seq", "size"), first_seen=("seq", "min"), last_seen=("seq", "max")).reset_index())
    stats["first_seen"], stats["last_seen"] = stats["first_seen"].map(labels), stats["last_seen"].map(labels)
    geo_out = geo.merge(stats, on=["seat", "municipality", "district"])
    mun_names = ek.municipalities.set_index("municipality_code")["name"]
    dist_names = ek.districts.set_index("district_code")["name"]
    geo_out["municipality_name_ekatte"] = geo_out["municipality_code"].map(mun_names)
    geo_out["district_name_ekatte"] = geo_out["district_code"].map(dist_names)
    geo_out["ekatte_version"] = ek.version
    geo_out["mapping_version"] = MAPPING_VERSION
    geo_out.rename(columns={"seat": "seat_raw", "municipality": "municipality_raw", "district": "district_raw"}).sort_values(
        ["district_code", "municipality_code", "seat_raw"], na_position="last").to_csv(TABLES_DIR / "geography_mapping.csv", index=False)
    cov = active.groupby("snapshot_id").agg(
        rows=("geo_level", "size"),
        settlement=("geo_level", lambda s: (s == "settlement").sum()),
        municipality_only=("geo_level", lambda s: (s == "municipality").sum()),
        district_only=("geo_level", lambda s: (s == "district").sum()),
        unknown=("geo_level", lambda s: (s == "unknown").sum()),
        exact=("geo_method", lambda s: (s == "exact").sum()),
        normalized_rule=("geo_method", lambda s: s.isin(["settlement+district", "settlement+municipality"]).sum()),
        district_corrected=("geo_flags", lambda s: s.str.contains("district_corrected").sum()),
        municipality_corrected=("geo_flags", lambda s: s.str.contains("municipality_corrected|municipality_empty_filled").sum()),
    ).reindex(a_snaps["snapshot_id"]).reset_index()
    cov.insert(1, "snapshot_label", cov["snapshot_id"].map(lab))
    cov.to_csv(TABLES_DIR / "geo_coverage.csv", index=False)
    ek.municipalities.merge(ek.districts.rename(columns={"name": "district_name"})[["district_code", "district_name"]],
                            on="district_code")[["municipality_code", "name", "district_code", "district_name"]].to_csv(
        TABLES_DIR / "ekatte_municipalities.csv", index=False)

    # ---------- identity quality per snapshot ----------
    iq = []
    for sid in a_snaps["snapshot_id"]:
        d = active[active["snapshot_id"] == sid]
        ent = d["legal_entity_id"].dropna()
        iq.append({"snapshot_id": sid, "snapshot_label": lab[sid], "rows": len(d),
                   "registration_no_distinct": d["registration_no"].nunique(),
                   "registration_no_malformed": int((~d["regno_valid"]).sum()),
                   "registration_no_duplicated_rows": int(d["registration_no"].duplicated(keep=False).sum()),
                   **{f"eik_{k}": int(vv) for k, vv in Counter(d["eik_status"]).items()},
                   **{f"entity_rule_{k}": int(vv) for k, vv in Counter(d["legal_entity_rule"]).items()},
                   "legal_entities_distinct": int(ent.nunique()),
                   "rows_without_legal_entity": int(d["legal_entity_id"].isna().sum()),
                   "entities_with_multiple_registrations": int((ent.value_counts() > 1).sum()),
                   "rows_of_entities_with_multiple_registrations": int(ent.duplicated(keep=False).sum()),
                   "prefixes_distinct": d["prefix"].nunique(),
                   "prefix_federation_exceptions": int((d["federation_rule"].isin(["anomaly_kept_as_stated", "no_valid_prefix"])).sum())})
    pd.DataFrame(iq).fillna(0).to_csv(TABLES_DIR / "identity_quality.csv", index=False)

    # stability of keys through time
    v = active[active["regno_valid"]]
    per_regno = v.groupby("registration_no").agg(
        n_entities=("legal_entity_id", lambda s: s.dropna().nunique()),
        n_names=("club_name", lambda s: s.map(name_key).nunique()),
        n_seats=("settlement_ekatte", lambda s: s.dropna().nunique()),
        n_municipalities=("municipality_code", lambda s: s.dropna().nunique()),
        n_districts=("district_code", lambda s: s.dropna().nunique()),
        n_sports=("sport_canonical", "nunique"), n_federations=("federation_canonical", "nunique"),
        n_benefit=("benefit", lambda s: s[s.isin(["обществена", "частна", "ТЗ"])].nunique()),
        n_regdates=("registration_date", lambda s: s.dropna().nunique()),
        n_snapshots=("snapshot_id", "nunique"))
    per_entity = v.dropna(subset=["legal_entity_id"]).groupby("legal_entity_id").agg(
        n_regnos=("registration_no", "nunique"), n_prefixes=("prefix", "nunique"))
    concurrent = v.dropna(subset=["legal_entity_id"]).groupby(["snapshot_id", "legal_entity_id"])["registration_no"].nunique()
    ever_concurrent = concurrent[concurrent > 1].reset_index()["legal_entity_id"].nunique()
    stab = [
        ("registration_numbers_observed", len(per_regno), "distinct well-formed registration numbers in all active snapshots"),
        ("registration_numbers_with_changed_legal_entity", int((per_regno["n_entities"] > 1).sum()), "same number, more than one resolved EIK over time"),
        ("registration_numbers_with_changed_name", int((per_regno["n_names"] > 1).sum()), "after name-key normalisation"),
        ("registration_numbers_with_changed_settlement", int((per_regno["n_seats"] > 1).sum()), "EKATTE code changed"),
        ("registration_numbers_with_changed_municipality", int((per_regno["n_municipalities"] > 1).sum()), ""),
        ("registration_numbers_with_changed_district", int((per_regno["n_districts"] > 1).sum()), ""),
        ("registration_numbers_with_changed_sport", int((per_regno["n_sports"] > 1).sum()), "canonical sport"),
        ("registration_numbers_with_changed_federation", int((per_regno["n_federations"] > 1).sum()), "canonical federation label"),
        ("registration_numbers_with_changed_benefit", int((per_regno["n_benefit"] > 1).sum()), "normalised benefit type"),
        ("registration_numbers_with_changed_registration_date", int((per_regno["n_regdates"] > 1).sum()), "parsed ISO date"),
        ("legal_entities_observed", len(per_entity), "distinct resolved EIK in all active snapshots"),
        ("legal_entities_with_multiple_registration_numbers_over_time", int((per_entity["n_regnos"] > 1).sum()), ""),
        ("legal_entities_with_registrations_under_multiple_prefixes", int((per_entity["n_prefixes"] > 1).sum()), ""),
        ("legal_entities_with_concurrent_registrations", int(ever_concurrent), "more than one registration in the same snapshot"),
    ]
    pd.DataFrame(stab, columns=["metric", "value", "note"]).assign(rules_version=RULES_VERSION).to_csv(
        TABLES_DIR / "identity_stability.csv", index=False)

    # ---------- deletion records and matching ----------
    snaps_all = snaps.copy()
    hist = build_registration_history(active, snaps_all)
    d_snaps = snaps[snaps["kind"] == "deleted"].sort_values("sort_date").reset_index(drop=True)
    dseq = dict(zip(d_snaps["snapshot_id"], range(len(d_snaps))))
    deleted["dseq"] = deleted["snapshot_id"].map(dseq)
    deleted["name_key"] = deleted["club_name"].map(name_key)
    deleted["rec_key"] = deleted["registration_no"] + "|" + deleted["deletion_date"].fillna("") + "|" + deleted["name_key"]
    deleted["dup_rank"] = deleted.groupby(["snapshot_id", "rec_key"]).cumcount()
    deleted["rec_key"] = deleted["rec_key"] + "|" + deleted["dup_rank"].astype(str)
    recs = (deleted.sort_values("dseq").groupby("rec_key").agg(
        registration_no=("registration_no", "first"), deletion_date=("deletion_date", "first"),
        club_name=("club_name", "last"), seat=("seat", "last"), sport=("sport", "last"),
        sport_canonical=("sport_canonical", "last"), deletion_reason=("deletion_reason", "last"),
        first_seen=("snapshot_id", "first"), last_seen=("snapshot_id", "last"),
        n_snapshots=("snapshot_id", "nunique"), first_dseq=("dseq", "min"), last_dseq=("dseq", "max")).reset_index())
    recs = recs.sort_values(["deletion_date", "registration_no", "rec_key"]).reset_index(drop=True)
    recs["deletion_record_id"] = [f"DR{n:05d}" for n in range(1, len(recs) + 1)]
    recs["prefix"] = recs["registration_no"].str[:3]
    recs["placeholder_regno"] = recs["registration_no"].map(is_placeholder_regno)
    recs["in_latest_list"] = recs["last_dseq"] == len(d_snaps) - 1
    recs["presence_gap"] = (recs["last_dseq"] - recs["first_dseq"] + 1) != recs["n_snapshots"]
    pend = snaps.set_index("snapshot_id")["period_end"]
    recs["first_seen_period_end"] = recs["first_seen"].map(pend)
    recs["last_seen_period_end"] = recs["last_seen"].map(pend)
    match = match_deletion_records(recs, hist, active, snaps_all)
    recs = recs.merge(match, on="deletion_record_id")
    recs["deletion_date_quality"] = deletion_date_quality(recs)
    # geography of deletion records: matched registration (confirmed/probable) first, else unique seat name
    last_geo = (active[active["regno_valid"]].assign(seq=active["snapshot_id"].map(seq)).sort_values("seq")
                .groupby("registration_no")[["settlement_ekatte", "municipality_code", "district_code", "geo_level", "legal_entity_id"]].last())
    geo_rows = []
    for r in recs.itertuples(index=False):
        if r.match_status in ("confirmed", "probable") and r.matched_registration_no in last_geo.index:
            g = last_geo.loc[r.matched_registration_no]
            geo_rows.append({"settlement_ekatte": g["settlement_ekatte"], "municipality_code": g["municipality_code"],
                             "district_code": g["district_code"], "geo_level": g["geo_level"],
                             "geo_method": "via_matched_registration", "geo_flags": "",
                             "legal_entity_id": g["legal_entity_id"]})
        else:
            geo_rows.append({**match_seat_only(ek, r.seat), "legal_entity_id": None})
    recs = pd.concat([recs, pd.DataFrame(geo_rows)], axis=1)
    deleted = deleted.merge(recs[["rec_key", "deletion_record_id"]], on="rec_key", how="left")

    summary = (recs.groupby(["match_status", "match_rule"]).agg(
        deletion_records=("deletion_record_id", "size"), in_latest_list=("in_latest_list", "sum")).reset_index())
    summary["share_of_records"] = (summary["deletion_records"] / len(recs)).round(4)
    summary["rules_version"] = RULES_VERSION
    summary.to_csv(TABLES_DIR / "deletion_match_summary.csv", index=False)
    (recs.groupby(["deletion_date_quality", "evidence"], dropna=False).agg(
        deletion_records=("deletion_record_id", "size"), in_latest_list=("in_latest_list", "sum")).reset_index()
     .to_csv(TABLES_DIR / "deletion_date_quality.csv", index=False))
    dgeo = recs.groupby(["geo_level", "geo_method"]).size().reset_index(name="deletion_records")
    dgeo.to_csv(TABLES_DIR / "deletion_geo_coverage.csv", index=False)

    # private review file: hard cases with fuzzy candidates (identifiers only; candidates are for humans)
    review = recs[recs["match_status"].isin(["probable", "ambiguous", "unmatched", "conflict"])].copy()
    cand_col = []
    by_prefix = {p: g for p, g in hist.groupby("prefix")}
    for r in review.itertuples(index=False):
        pool = by_prefix.get(r.prefix)
        cands = []
        if pool is not None and r.match_status in ("ambiguous", "unmatched"):
            nk = name_key(r.club_name)
            scored = sorted(((name_similarity(nk, k), regno) for regno, h in pool.iterrows() for k in h["name_keys"]), reverse=True)
            seen = []
            for sc, regno in scored:
                if sc < 0.75 or len(seen) >= 3:
                    break
                if regno not in seen:
                    seen.append(regno)
                    cands.append(f"{regno}:{sc:.2f}")
        cand_col.append("|".join(cands))
    review["fuzzy_candidates_for_review"] = cand_col
    review[["deletion_record_id", "registration_no", "deletion_date", "club_name", "seat", "sport", "first_seen",
            "last_seen", "match_status", "match_rule", "matched_registration_no", "name_similarity", "seat_equal",
            "sport_equal", "n_candidates", "evidence", "deletion_date_quality", "fuzzy_candidates_for_review"]].to_csv(
        REPORTS_PRIVATE / "match_review.csv", index=False)

    # ---------- effect of normalisation ----------
    eff = []
    for sid in a_snaps["snapshot_id"]:
        d = active[active["snapshot_id"] == sid]
        eff.append({"snapshot_id": sid, "snapshot_label": lab[sid],
                    "sport_distinct_raw": d.loc[d["sport"] != "", "sport"].nunique(),
                    "sport_distinct_canonical": d.loc[d["sport_canonical"] != "", "sport_canonical"].nunique(),
                    "rows_sport_changed_by_mapping": int((d["sport"] != d["sport_canonical"]).sum()),
                    "federation_distinct_raw": d["federation_name"].nunique(),
                    "federation_distinct_canonical": d["federation_canonical"].nunique(),
                    "rows_federation_changed_by_mapping": int((d["federation_name"] != d["federation_canonical"]).sum()),
                    "benefit_distinct_raw": d.loc[d["benefit_raw"] != "", "benefit_raw"].nunique(),
                    "benefit_distinct_normalized": d["benefit"].nunique(),
                    "rows_benefit_changed_by_mapping": int((d["benefit_raw"] != d["benefit"]).sum()),
                    "district_distinct_raw": d["district"].nunique(),
                    "district_distinct_code": d["district_code"].nunique(),
                    "rows_district_differs_from_stated": int(d["geo_flags"].str.contains("district_corrected").sum()),
                    "municipality_distinct_raw": d.loc[d["municipality"] != "", "municipality"].nunique(),
                    "municipality_distinct_code": d["municipality_code"].nunique(),
                    "eik_distinct_raw": d.loc[d["eik"] != "", "eik"].nunique(),
                    "legal_entities_distinct": d["legal_entity_id"].nunique()})
    pd.DataFrame(eff).to_csv(TABLES_DIR / "normalization_effect.csv", index=False)

    active.to_parquet(PROCESSED_PRIVATE / "active_enriched.parquet", index=False)
    deleted.drop(columns=["rec_key", "dup_rank"]).to_parquet(PROCESSED_PRIVATE / "deleted_enriched.parquet", index=False)
    recs.drop(columns=["rec_key"]).to_parquet(PROCESSED_PRIVATE / "deletion_records.parquet", index=False)
    hist.reset_index().to_parquet(PROCESSED_PRIVATE / "registration_history.parquet", index=False)

    print(f"normalize: geo levels={dict(Counter(active['geo_level']))}")
    print(f"sport labels raw={active.loc[active['sport'] != '', 'sport'].nunique()} canonical={active['sport_canonical'].nunique()}; "
          f"federation labels raw={active['federation_name'].nunique()} canonical={active['federation_canonical'].nunique()}")
    print(f"legal entity rules={dict(Counter(active['legal_entity_rule']))}")
    print(f"deletion records={len(recs)} match={dict(Counter(recs['match_status']))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
