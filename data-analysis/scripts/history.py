#!/usr/bin/env python3
"""Offline step 3: historical reconstruction from observed snapshots.

Outputs: reports/tables/{snapshot_summary,snapshot_transitions,registration_event_summary,
         deletion_event_summary,disappearance_reconciliation,yearly_series,publication_intervals,
         registration_lag}.csv and data/processed/private/transition_details.parquet
"""
import pandas as pd

import _bootstrap  # noqa: F401
from sportatlas.common import PROCESSED_PRIVATE, TABLES_DIR, ensure_dirs
from sportatlas.history import compute_transition, prepare

GAP_DAYS = 62  # an interval longer than two months means at least one monthly edition is missing


def main() -> int:
    ensure_dirs()
    active = prepare(pd.read_parquet(PROCESSED_PRIVATE / "active_enriched.parquet"))
    recs = pd.read_parquet(PROCESSED_PRIVATE / "deletion_records.parquet")
    deleted = pd.read_parquet(PROCESSED_PRIVATE / "deleted_enriched.parquet")
    snaps = pd.read_csv(PROCESSED_PRIVATE / "snapshots.csv", dtype={"resource_id": str})
    a_snaps = snaps[snaps["kind"] == "active"].sort_values("sort_date").reset_index(drop=True)
    d_snaps = snaps[snaps["kind"] == "deleted"].sort_values("sort_date").reset_index(drop=True)
    by_snap = {sid: g for sid, g in active.groupby("snapshot_id")}
    d_rows = deleted.groupby("snapshot_id").size()
    d_by_label = dict(zip(d_snaps["snapshot_label"], d_snaps["snapshot_id"]))

    # ---------- snapshot summary ----------
    summ = []
    for s in a_snaps.itertuples(index=False):
        d = by_snap[s.snapshot_id]
        did = d_by_label.get(s.snapshot_label)
        summ.append({
            "snapshot_id": s.snapshot_id, "snapshot_label": s.snapshot_label, "precision": s.precision,
            "period_end": s.period_end, "resource_id": s.resource_id, "identical_to": s.identical_to,
            "registry_records": len(d), "registration_numbers_valid": int(d["regno_valid"].sum()),
            "legal_entities_distinct": int(d["legal_entity_id"].nunique()),
            "records_without_legal_entity": int(d["legal_entity_id"].isna().sum()),
            "districts_with_records": int(d["district_code"].nunique()),
            "municipalities_with_records": int(d["municipality_code"].nunique()),
            "settlements_with_records": int(d["settlement_ekatte"].nunique()),
            "records_geo_unknown_municipality": int(d["municipality_code"].isna().sum()),
            "sports_canonical": int(d["sport_canonical"].nunique()),
            "sports_raw": int(d.loc[d["sport"] != "", "sport"].nunique()),
            "federation_prefixes": int(d["prefix"].nunique()),
            "benefit_public": int((d["benefit"] == "обществена").sum()),
            "benefit_private": int((d["benefit"] == "частна").sum()),
            "benefit_tz": int((d["benefit"] == "ТЗ").sum()),
            "benefit_unknown_or_unrecognized": int(d["benefit"].isin(["unknown", "unrecognized"]).sum()),
            "max_registration_date": d["registration_date"].max(),
            "deleted_list_snapshot": did, "deleted_list_rows": int(d_rows[did]) if did else None,
        })
    summary = pd.DataFrame(summ)
    summary.to_csv(TABLES_DIR / "snapshot_summary.csv", index=False)

    # ---------- transitions ----------
    matched = recs[recs["match_status"].isin(["confirmed", "probable"])]
    del_by_regno = matched.groupby("matched_registration_no").agg(
        deletion_date=("deletion_date", "max"), first_list=("first_seen_period_end", "min"),
        quality=("deletion_date_quality", "first"))
    first_entity_seq = {}
    trans, details = [], []
    seen_entities: set = set()
    seen_regnos: set = set()
    for i, s in enumerate(a_snaps.itertuples(index=False)):
        cur = by_snap[s.snapshot_id]
        if i > 0:
            ps = a_snaps.iloc[i - 1]
            prev = by_snap[ps.snapshot_id]
            c, det = compute_transition(prev, cur)
            days = (pd.Timestamp(s.period_end) - pd.Timestamp(ps.period_end)).days
            cur_idx = cur[cur["regno_valid"]].set_index("registration_no")
            app = det[det["status"] == "appeared"]["registration_no"]
            app_rows = cur_idx.loc[app]
            new_by_date = app_rows["registration_date"] > ps.period_start if len(app_rows) else pd.Series(dtype=bool)
            entity_known = app_rows["legal_entity_id"].isin(seen_entities) if len(app_rows) else pd.Series(dtype=bool)
            regno_seen_before = app_rows.index.isin(list(seen_regnos)) if len(app_rows) else []
            dis = det[det["status"] == "disappeared"]["registration_no"]
            dis_del = del_by_regno.reindex(dis)
            explained = dis_del["first_list"].notna()
            trans.append({
                "from_snapshot": ps.snapshot_id, "to_snapshot": s.snapshot_id,
                "from_label": ps.snapshot_label, "to_label": s.snapshot_label,
                "days_between_period_ends": days, "gap_pair": days > GAP_DAYS,
                "identical_files": s.identical_to == ps.snapshot_id,
                "schema_change": (ps.snapshot_label <= "2022-04") != (s.snapshot_label <= "2022-04") or s.snapshot_label == "2025-02",
                **c,
                "appeared_registered_after_prev_period_start": int(new_by_date.sum()),
                "appeared_with_older_registration_date": int((~new_by_date).sum()),
                "appeared_legal_entity_seen_before": int(entity_known.sum()),
                "appeared_same_number_seen_before": int(sum(regno_seen_before)),
                "disappeared_with_matched_deletion_record": int(explained.sum()),
                "disappeared_without_deletion_record": int((~explained).sum()),
            })
            det.insert(0, "to_snapshot", s.snapshot_id)
            det.insert(0, "from_snapshot", ps.snapshot_id)
            details.append(det[det["status"] != "unchanged"])
        seen_entities |= set(cur["legal_entity_id"].dropna())
        seen_regnos |= set(cur.loc[cur["regno_valid"], "registration_no"])
    transitions = pd.DataFrame(trans)
    transitions.to_csv(TABLES_DIR / "snapshot_transitions.csv", index=False)
    pd.concat(details, ignore_index=True).to_parquet(PROCESSED_PRIVATE / "transition_details.parquet", index=False)

    # ---------- publication intervals ----------
    pub = []
    for kind, frame in (("active", a_snaps), ("deleted", d_snaps)):
        for i, s in enumerate(frame.itertuples(index=False)):
            prev = frame.iloc[i - 1] if i else None
            pub.append({"kind": kind, "snapshot_label": s.snapshot_label, "published_at": s.published_at,
                        "days_since_prev_label": (pd.Timestamp(s.period_end) - pd.Timestamp(prev.period_end)).days if i else None,
                        "days_since_prev_publication": (pd.Timestamp(s.published_at) - pd.Timestamp(prev.published_at)).days if i else None,
                        "publication_lag_days_after_period_end": (pd.Timestamp(s.published_at).normalize() - pd.Timestamp(s.period_end)).days})
    pd.DataFrame(pub).to_csv(TABLES_DIR / "publication_intervals.csv", index=False)

    # ---------- explicit registration events ----------
    seq = dict(zip(a_snaps["snapshot_id"], range(len(a_snaps))))
    v = active[active["regno_valid"]].assign(seq=active["snapshot_id"].map(seq)).sort_values("seq")
    latest_id = a_snaps["snapshot_id"].iloc[-1]
    reg = v.groupby("registration_no").agg(registration_date=("registration_date", "last"),
                                           first_seq=("seq", "min"), last_seq=("seq", "max"),
                                           prefix=("prefix", "first"), sport=("sport_canonical", "last"),
                                           district_code=("district_code", "last"))
    reg["in_latest"] = reg["last_seq"] == len(a_snaps) - 1
    reg["month"] = reg["registration_date"].str[:7]
    reg["first_seen_period_end"] = reg["first_seq"].map(a_snaps["period_end"])
    reg["lag_days"] = (pd.to_datetime(reg["first_seen_period_end"]) - pd.to_datetime(reg["registration_date"])).dt.days
    months = pd.period_range("2019-01", a_snaps["period_end"].iloc[-1][:7], freq="M").astype(str)
    a_months = set(a_snaps["snapshot_label"].str[:7])
    ev = pd.DataFrame({"month": months})
    ev["registrations_observed_in_any_snapshot"] = ev["month"].map(reg.groupby("month").size()).fillna(0).astype(int)
    ev["of_which_in_latest_snapshot"] = ev["month"].map(reg[reg["in_latest"]].groupby("month").size()).fillna(0).astype(int)
    ev["month_has_active_snapshot"] = ev["month"].isin(a_months)

    def coverage(m: str) -> str:
        if m < "2019-07":
            return "before_first_snapshot (only records still listed in 07.2019 or later are visible)"
        if "2022-05" <= m <= "2024-12":
            return "archive_gap (only records still listed in 01.2025 or later are visible)"
        return "covered_by_snapshots"
    ev["coverage"] = ev["month"].map(coverage)
    ev.to_csv(TABLES_DIR / "registration_event_summary.csv", index=False)
    lag = reg[(reg["first_seq"] > 0) & reg["lag_days"].notna()]
    lag = lag[lag["first_seq"].map(lambda q: not transitions.iloc[q - 1]["gap_pair"])]
    lag_tbl = lag["lag_days"].describe(percentiles=[0.5, 0.9, 0.99]).round(1).reset_index()
    lag_tbl.columns = ["statistic", "days_between_registration_date_and_first_snapshot_period_end"]
    lag_tbl.to_csv(TABLES_DIR / "registration_lag.csv", index=False)

    # ---------- explicit deletion events (deduplicated records across the cumulative lists) ----------
    ok = recs[recs["deletion_date_quality"] == "ok"].assign(month=lambda d: d["deletion_date"].str[:7])
    dm = pd.DataFrame({"month": pd.period_range("2020-01", d_snaps["period_end"].iloc[-1][:7], freq="M").astype(str)})
    dm["deletion_records_dated"] = dm["month"].map(ok.groupby("month").size()).fillna(0).astype(int)
    dm["of_which_placeholder_number"] = dm["month"].map(ok[ok["placeholder_regno"]].groupby("month").size()).fillna(0).astype(int)
    dm["of_which_matched_confirmed_or_probable"] = dm["month"].map(
        ok[ok["match_status"].isin(["confirmed", "probable"])].groupby("month").size()).fillna(0).astype(int)
    first_list_date = d_snaps["period_start"].iloc[0]
    dm["coverage"] = dm["month"].map(lambda m: "listed_retrospectively (first deleted list is 10.2021)" if m < first_list_date[:7] else "within_deleted_list_series")
    dm.to_csv(TABLES_DIR / "deletion_event_summary.csv", index=False)
    totals = pd.DataFrame([
        ("deletion_records_distinct_across_all_lists", len(recs)),
        ("in_latest_list", int(recs["in_latest_list"].sum())),
        ("no_longer_in_latest_list", int((~recs["in_latest_list"]).sum())),
        ("of_which_reinstated_in_active_register", int(recs["evidence"].fillna("").str.contains("reinstated").sum())),
        ("with_usable_date", len(ok)),
        ("date_equals_registration_date_excluded", int((recs["deletion_date_quality"] == "equals_registration_date").sum())),
        ("date_sequential_autofill_excluded", int((recs["deletion_date_quality"] == "sequential_autofill_suspect").sum())),
        ("placeholder_registration_number", int(recs["placeholder_regno"].sum())),
        ("rows_summed_over_all_lists_NOT_a_count_of_events", int(len(deleted))),
        ("legal_entities_of_matched_records_active_later_under_other_number", None),
    ], columns=["metric", "value"])
    # proven re-entry: the legal entity of a matched deletion record is present in the latest snapshot
    latest_entities = active[active["snapshot_id"] == latest_id].set_index("legal_entity_id")["registration_no"]
    m = recs[recs["legal_entity_id"].notna() & recs["in_latest_list"]]
    back = m[m["legal_entity_id"].isin(latest_entities.index)]
    back_other = back[back.apply(lambda r: latest_entities[[r["legal_entity_id"]]].ne(r["matched_registration_no"]).any(), axis=1)]
    totals.loc[totals["metric"] == "legal_entities_of_matched_records_active_later_under_other_number", "value"] = back_other["legal_entity_id"].nunique()
    totals.to_csv(TABLES_DIR / "deletion_event_totals.csv", index=False)

    # ---------- reconciliation: disappeared registration numbers vs explicit deletion records ----------
    gone = reg[~reg["in_latest"]].copy()
    gone["last_label"] = gone["last_seq"].map(a_snaps["snapshot_label"])
    gone["has_deletion_record"] = gone.index.isin(del_by_regno.index)
    gone["window"] = gone["last_seq"].map(
        lambda q: f"{a_snaps['snapshot_label'][q]} -> {a_snaps['snapshot_label'][q + 1]}")
    gone["window_is_gap"] = gone["last_seq"].map(lambda q: bool(transitions.iloc[q]["gap_pair"]))
    rec_tbl = gone.groupby(["window_is_gap", "has_deletion_record"]).size().reset_index(name="registration_numbers")
    rec_tbl.to_csv(TABLES_DIR / "disappearance_reconciliation.csv", index=False)

    # ---------- yearly series: last snapshot available in each year (never presented as 31.12) ----------
    ys = summary.assign(year=summary["snapshot_label"].str[:4]).groupby("year").tail(1)
    all_years = pd.DataFrame({"year": [str(y) for y in range(2019, int(a_snaps["snapshot_label"].iloc[-1][:4]) + 1)]})
    ys = all_years.merge(ys[["year", "snapshot_label", "period_end", "registry_records", "legal_entities_distinct",
                             "municipalities_with_records", "sports_canonical"]], on="year", how="left")
    ys["note"] = ys.apply(lambda r: "no snapshot published for this year - not interpolated" if pd.isna(r["snapshot_label"])
                          else ("last available snapshot in the year; not a 31.12 value" if not str(r["period_end"]).endswith("12-31")
                                else "labelled 12.YYYY (state near the end of December)"), axis=1)
    ys.to_csv(TABLES_DIR / "yearly_series.csv", index=False)

    bad = transitions[~transitions["balance_ok"]]
    print(f"history: {len(summary)} active snapshots, {len(transitions)} transitions "
          f"({int(transitions['gap_pair'].sum())} across gaps), balance failures={len(bad)}")
    print(f"deletion records={len(recs)} usable dates={len(ok)}; disappeared numbers={len(gone)} "
          f"with deletion record={int(gone['has_deletion_record'].sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
