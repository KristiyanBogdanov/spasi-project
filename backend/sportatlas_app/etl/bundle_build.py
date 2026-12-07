"""Build a bundle: the minimal projection of the registry + geometries + manifest.

Nothing identifying leaves this module: registration numbers and EIK are replaced by surrogate integer
keys that exist only in memory while the bundle is built, and names never enter the bundle at all.
The build is deterministic - the same inputs give byte-identical files.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..db.tables import BUNDLE_TABLES
from ..methodology import BUNDLE_FORMAT, PROJECTION_VERSION, methodology_version
from .geo_build import build_geo_assets
from .inventory import InputSelection
from .pipeline import rules_versions
from .reference import ReferenceSet
from .runtime import EtlError, read_json, say, utc_now, write_json_atomic

UNKNOWN_SPORT = "s000"
UNKNOWN_FEDERATION = "000"
UNKNOWN_SPORT_NAME = "неизвестна категория"
UNKNOWN_FEDERATION_NAME = "неизвестна федерация"
BENEFIT = {"обществена": "public", "частна": "private", "ТЗ": "tz"}
COMPARABILITY_RANK = {"stable": 0, "relabelled": 1, "unreviewed": 2, "scope_changed": 3}


@dataclass
class BundleInfo:
    path: Path
    revision_id: str
    manifest: dict
    reused: bool = False


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv_bytes(columns: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue().encode("utf-8")


def _frame_bytes(df, columns: list[str]) -> bytes:
    return df[columns].to_csv(index=False, lineterminator="\n").encode("utf-8")


def _git_state() -> dict:
    try:
        root = Path(__file__).resolve().parents[3]
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True, timeout=10)
        if commit.returncode == 0:
            return {"git_commit": commit.stdout.strip(), "dirty": bool(dirty.stdout.strip())}
    except (OSError, subprocess.SubprocessError):
        pass
    import os

    return {"git_commit": os.environ.get("SPORTATLAS_GIT_COMMIT", "unknown"), "dirty": None}


def _source_info(settings: Settings, data_mode: str) -> dict:
    """Publisher, dataset and licence as stated by the portal (shown with every result)."""
    from .runtime import source_config

    cfg = source_config(settings)
    disc = read_json(settings.egov_raw / "state" / "discovery.json", {}) or {}
    dataset = disc.get("dataset") or {}
    terms = (disc.get("terms_of_use") or {}).get("name")
    if data_mode == "fixture":
        return {
            "publisher": (dataset.get("org") or {}).get("name"),
            "dataset_name": dataset.get("name"),
            "dataset_id": dataset.get("uri"),
            "dataset_url": None,
            "license": terms,
            "license_url": None,
            "portal": None,
        }
    return {
        "publisher": (dataset.get("org") or {}).get("name"),
        "dataset_name": dataset.get("name"),
        "dataset_id": cfg["egov"]["dataset_uri"],
        "dataset_url": cfg["egov"]["dataset_page"],
        "license": terms,
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/deed.bg",
        "portal": cfg["egov"]["source"],
    }


def _dense_keys(df, value_col: str, seq_col: str) -> dict:
    """Deterministic surrogate keys: order by (first snapshot in which the value was seen, value)."""
    first = df.groupby(value_col)[seq_col].min().reset_index().sort_values([seq_col, value_col])
    return {v: i for i, v in enumerate(first[value_col], start=1)}


def _category_notes(data_mode: str = "portal") -> dict:
    from sportatlas.common import CONFIG_DIR

    data = read_json(Path(CONFIG_DIR) / "category_notes.json", {"version": "category-notes-0", "sports": [], "federations": []})
    sports, federations, version = (
        list(data.get("sports", [])),
        list(data.get("federations", [])),
        data.get("version", "category-notes-0"),
    )
    if data_mode == "fixture":  # the synthetic source brings its own reviewed notes
        from .fixture_source import FIXTURE_NOTES

        sports += FIXTURE_NOTES["sports"]
        federations += FIXTURE_NOTES["federations"]
        version += "+fixture"
    return {
        "version": version,
        "sports": {(e["prefix"], e["raw_value"]): e for e in sports},
        "federations": {(e["prefix"], e["raw_value"]): e for e in federations},
    }


def _comparability(prefixes: list[str], mapping, rules: set[str], notes: dict) -> tuple[str, str]:
    """Classify a category/federation from the reviewed notes; unreviewed label changes stay flagged."""
    level, texts = "stable", []
    rows = mapping[mapping["prefix"].isin(prefixes) & mapping["rule"].isin(rules)]
    for r in rows.sort_values(["prefix", "raw_value"]).itertuples(index=False):
        entry = notes.get((r.prefix, r.raw_value))
        cls = (entry or {}).get("classification", "unreviewed")
        cls = "stable" if cls == "spelling" else cls
        if cls not in COMPARABILITY_RANK:
            cls = "unreviewed"
        if COMPARABILITY_RANK[cls] > COMPARABILITY_RANK[level]:
            level = cls
        if entry and entry.get("note"):
            texts.append(entry["note"])
    return level, " ".join(texts)


def build_bundle(
    settings: Settings,
    refs: ReferenceSet,
    selection: InputSelection,
    processed_dir: Path,
    reports_dir: Path,
    out_root: Path,
    data_mode: str,
    catalog_out: Path | None = None,
    log_tag: str = "bundle",
) -> BundleInfo:
    import pandas as pd
    from sportatlas.geo import load_ekatte
    from sportatlas.identity import name_key
    from sportatlas.reasons import classify_reason

    notes = _category_notes(data_mode)
    rules = {
        **rules_versions(),
        "projection": PROJECTION_VERSION,
        "methodology": methodology_version(),
        "category_notes": notes["version"],
    }
    reference = {"files": refs.version_summary()}
    revision_basis = {
        "bundle_format": BUNDLE_FORMAT,
        "input_manifest_hash": selection.input_manifest_hash,
        "resource_status_hash": selection.status_hash,
        "rules": rules,
        "reference": reference,
        "data_mode": data_mode,
    }
    revision_id = "r-" + _sha256(json.dumps(revision_basis, sort_keys=True, separators=(",", ":")).encode())[:12]
    final_dir = out_root / revision_id
    if (final_dir / "manifest.json").exists() and (final_dir / ".verified").exists():
        say(log_tag, f"bundle {revision_id} already built and verified; reused")
        return BundleInfo(final_dir, revision_id, read_json(final_dir / "manifest.json"), reused=True)

    # ---------------- inputs ----------------
    snaps = pd.read_csv(processed_dir / "snapshots.csv", dtype=str, keep_default_na=False)
    used = {(p["snapshot_id"], p["resource_id"], p["sha256"]) for p in selection.pin}
    have = set(zip(snaps["snapshot_id"], snaps["resource_id"], snaps["sha256"]))
    if used != have:
        raise EtlError(
            "pipeline_outputs_stale",
            "the processed tables do not match the selected inputs",
            "run `sportatlas-etl pipeline run` before building the bundle",
        )
    active = pd.read_parquet(processed_dir / "active_enriched.parquet")
    recs = pd.read_parquet(processed_dir / "deletion_records.parquet")
    deleted = pd.read_parquet(processed_dir / "deleted_enriched.parquet")
    sport_map = pd.read_csv(reports_dir / "tables" / "sport_mapping.csv", dtype=str, keep_default_na=False)
    fed_map = pd.read_csv(reports_dir / "tables" / "federation_mapping.csv", dtype=str, keep_default_na=False)
    warnings: list[dict] = list(selection.warnings) + list(refs.warnings)

    # ---------------- snapshots ----------------
    snaps["kind_out"] = snaps["kind"].map({"active": "active", "deleted": "deleted"})
    snaps = snaps.sort_values(["kind", "sort_date", "snapshot_label"]).reset_index(drop=True)
    snaps["seq_out"] = snaps.groupby("kind").cumcount()
    a_seq = dict(zip(snaps.loc[snaps["kind"] == "active", "snapshot_id"], snaps.loc[snaps["kind"] == "active", "seq_out"]))
    row_counts = {**active.groupby("snapshot_id").size().to_dict(), **deleted.groupby("snapshot_id").size().to_dict()}
    from .inventory import _portal_time

    snapshot_rows = [
        [
            s.snapshot_id,
            s.kind_out,
            s.snapshot_label,
            s.precision,
            s.sort_date,
            s.period_start,
            s.period_end,
            s.resource_id,
            s.sha256,
            s.identical_to or None,
            _portal_time(s.published_at) or None,
            int(row_counts.get(s.snapshot_id, 0)),
            int(s.seq_out),
        ]
        for s in snaps.sort_values("snapshot_id").itertuples(index=False)
    ]

    # ---------------- geography (EKATTE) ----------------
    arch = refs.ekatte_archives
    ek = load_ekatte(arch[-1], arch[:-1])
    districts = dict(zip(ek.districts["district_code"], ek.districts["name"]))
    municipalities = {
        c: (n, d) for c, n, d in ek.municipalities[["municipality_code", "name", "district_code"]].itertuples(index=False)
    }
    current = ek.settlements[~ek.settlements["historical_name"]].drop_duplicates("ekatte")
    settlement_rows = sorted(
        [e, n, t, m] for e, n, t, m in current[["ekatte", "name", "type", "municipality_code"]].itertuples(index=False)
    )
    district_rows = sorted([c, n] for c, n in districts.items())
    municipality_rows = sorted([c, n, d] for c, (n, d) in municipalities.items())

    # ---------------- categories and federations (from the data, never an enum in code) ----------------
    valid = active[active["regno_valid"]].copy()
    valid["seq"] = valid["snapshot_id"].map(a_seq)
    regular_s = sport_map[sport_map["rule"] != "anomaly_kept_as_stated"]
    regular_f = fed_map[fed_map["rule"] != "anomaly_kept_as_stated"]
    sport_of_prefix = regular_s.groupby("prefix")["canonical_value"].agg(lambda s: sorted(set(s))[0]).to_dict()
    fed_of_prefix = regular_f.groupby("prefix")["canonical_value"].agg(lambda s: sorted(set(s))[0]).to_dict()
    prefixes = sorted(valid["prefix"].unique())
    missing = [p for p in prefixes if p not in sport_of_prefix or p not in fed_of_prefix]
    if missing:
        raise EtlError("mapping_incomplete", f"{len(missing)} prefixes without a canonical category or federation")
    by_category: dict[str, list[str]] = {}
    for p in prefixes:
        by_category.setdefault(sport_of_prefix[p], []).append(p)
    sport_id_of_name: dict[str, str] = {}
    for name, plist in by_category.items():
        sport_id_of_name[name] = UNKNOWN_SPORT if name == "" else "s" + min(plist)
    ids = [v for v in sport_id_of_name.values() if v != UNKNOWN_SPORT]
    if len(set(ids)) != len(ids):
        raise EtlError("sport_id_collision", "two categories share the same smallest prefix")
    sport_of = {p: sport_id_of_name[sport_of_prefix[p]] for p in prefixes}
    anomalies = int((valid["sport_canonical"] != valid["prefix"].map(sport_of_prefix)).sum())
    if anomalies:
        warnings.append({"code": "sport_label_anomaly_rows", "detail": str(anomalies)})

    active["sport_id"] = active["prefix"].map(sport_of).where(active["regno_valid"], UNKNOWN_SPORT).fillna(UNKNOWN_SPORT)
    active["federation_id"] = active["prefix"].where(active["regno_valid"], UNKNOWN_FEDERATION).fillna(UNKNOWN_FEDERATION)
    active["seq"] = active["snapshot_id"].map(a_seq)
    snap_by_seq = {v: k for k, v in a_seq.items()}
    unknown_rows = int((active["sport_id"] == UNKNOWN_SPORT).sum())

    def span(df, key):
        g = df.groupby(key)["seq"].agg(["min", "max"])
        return {k: (snap_by_seq[int(lo)], snap_by_seq[int(hi)]) for k, lo, hi in g.itertuples()}

    sport_span = span(active, "sport_id")
    fed_span = span(active, "federation_id")
    sport_rows = []
    for name, plist in sorted(by_category.items(), key=lambda kv: sport_id_of_name[kv[0]]):
        sid = sport_id_of_name[name]
        if sid == UNKNOWN_SPORT:
            continue
        comp, note = _comparability(plist, sport_map, {"relabelled_within_prefix"}, notes["sports"])
        first, last = sport_span.get(sid, (None, None))
        sport_rows.append([sid, name, "|".join(sorted(plist)), first, last, comp, note or None])
    if unknown_rows or (recs["prefix"].map(lambda p: p not in sport_of)).any():
        first, last = sport_span.get(UNKNOWN_SPORT, (None, None))
        sport_rows.append([UNKNOWN_SPORT, UNKNOWN_SPORT_NAME, "", first, last, "stable", None])
    sport_rows.sort(key=lambda r: r[0])
    names_to_prefixes: dict[str, list[str]] = {}
    for p in prefixes:
        names_to_prefixes.setdefault(fed_of_prefix[p], []).append(p)
    fed_rows = []
    for p in prefixes:
        comp, note = _comparability([p], fed_map, {"renamed_within_prefix"}, notes["federations"])
        same = [q for q in names_to_prefixes[fed_of_prefix[p]] if q != p]
        first, last = fed_span.get(p, (None, None))
        fed_rows.append([p, fed_of_prefix[p], sport_of[p], first, last, "|".join(sorted(same)) or None, comp, note or None])
    if unknown_rows:
        first, last = fed_span.get(UNKNOWN_FEDERATION, (None, None))
        fed_rows.append([UNKNOWN_FEDERATION, UNKNOWN_FEDERATION_NAME, UNKNOWN_SPORT, first, last, None, "stable", None])
    fed_rows.sort(key=lambda r: r[0])
    known_federations = {r[0] for r in fed_rows}
    known_sports = {r[0] for r in sport_rows}

    def snapshot_labels(key: str, raw_col: str, fallback: dict[str, str]) -> list[list]:
        d = active[active["regno_valid"] & (active[raw_col] != "")]
        counts = d.groupby(["snapshot_id", key, raw_col]).size().reset_index(name="n")
        counts = counts.sort_values(["snapshot_id", key, "n", raw_col], ascending=[True, True, False, True])
        top = counts.drop_duplicates(["snapshot_id", key])
        out = {(s, k): lab for s, k, lab in top[["snapshot_id", key, raw_col]].itertuples(index=False)}
        present = active[["snapshot_id", key]].drop_duplicates()
        return sorted([s, k, out.get((s, k), fallback[k])] for s, k in present.itertuples(index=False))

    sport_label_rows = snapshot_labels("sport_id", "sport", {r[0]: r[1] for r in sport_rows})
    fed_label_rows = snapshot_labels("federation_id", "federation_name", {r[0]: r[1] for r in fed_rows})

    # ---------------- surrogate keys (in memory only) ----------------
    reg_key = _dense_keys(valid, "registration_no", "seq")
    with_entity = active[active["legal_entity_id"].notna()]
    entity_key = _dense_keys(with_entity, "legal_entity_id", "seq")

    valid["name_key"] = valid["club_name"].map(name_key)
    first_seen = valid.groupby(["registration_no", "name_key"])["seq"].transform("min")
    valid["name_rev"] = first_seen.groupby(valid["registration_no"]).rank(method="dense").astype(int)
    active["name_rev"] = valid["name_rev"].reindex(active.index)

    # ---------------- registration_fact ----------------
    fact = pd.DataFrame(
        {
            "snapshot_id": active["snapshot_id"],
            "row_no": active["snapshot_row_id"].str.split(":").str[-1].astype(int),
            "reg_key": active["registration_no"].where(active["regno_valid"]).map(reg_key).astype("Int64"),
            "entity_key": active["legal_entity_id"].map(entity_key).astype("Int64"),
            "entity_rule": active["legal_entity_rule"],
            "sport_id": active["sport_id"],
            "federation_id": active["federation_id"],
            "settlement_code": active["settlement_ekatte"],
            "municipality_code": active["municipality_code"],
            "district_code": active["district_code"],
            "geo_level": active["geo_level"],
            "registration_date": active["registration_date"],
            "benefit": active["benefit"].map(BENEFIT).fillna("unknown"),
            "name_rev": active["name_rev"].astype("Int64"),
        }
    ).sort_values(["snapshot_id", "row_no"])

    # ---------------- registration_event (one row per registration number) ----------------
    v = active[active["regno_valid"]].sort_values("seq")
    g = v.groupby("registration_no")
    events = pd.DataFrame(
        {
            "registration_date": g["registration_date"].last(),
            "sport_id": g["sport_id"].last(),
            "federation_id": g["federation_id"].last(),
            "municipality_code": g["municipality_code"].last(),
            "district_code": g["district_code"].last(),
            "first_seq": g["seq"].min(),
            "last_seq": g["seq"].max(),
            "n_snapshots": g["snapshot_id"].nunique(),
        }
    ).reset_index()
    # groupby.last() skips nulls; the event must carry the values of the last observation as they are
    last_rows = v.drop_duplicates("registration_no", keep="last").set_index("registration_no")
    for col in ("registration_date", "municipality_code", "district_code"):
        events[col] = events["registration_no"].map(last_rows[col])
    events["reg_key"] = events["registration_no"].map(reg_key)
    events["first_snapshot_id"] = events["first_seq"].map(snap_by_seq)
    events["last_snapshot_id"] = events["last_seq"].map(snap_by_seq)
    events = events.sort_values("reg_key")

    # ---------------- deletion events ----------------
    recs = recs.sort_values("deletion_record_id").reset_index(drop=True)
    recs["event_key"] = range(1, len(recs) + 1)
    matched = recs["match_status"].isin(["confirmed", "probable"])
    recs["reg_key"] = recs["matched_registration_no"].where(matched).map(reg_key).astype("Int64")
    if int(recs.loc[matched, "reg_key"].isna().sum()):
        raise EtlError("deletion_match_without_registration", "a matched deletion record points at an unknown registration")
    conflicts = ~recs["match_status"].isin(["confirmed", "probable", "ambiguous", "unmatched"])
    if int(conflicts.sum()):
        # a contradictory match is never promoted: the record stays in the totals as unmatched
        warnings.append({"code": "deletion_match_conflicts", "detail": str(int(conflicts.sum()))})
        recs.loc[conflicts, "match_status"] = "unmatched"
        recs.loc[conflicts, "reg_key"] = pd.NA
    name_to_sport = {r[1]: r[0] for r in sport_rows}

    def deletion_sport(prefix: str, canonical: str) -> str:
        if prefix in sport_of:
            return sport_of[prefix]
        return name_to_sport.get(canonical, UNKNOWN_SPORT)

    recs["sport_id"] = [deletion_sport(p, c) for p, c in zip(recs["prefix"], recs["sport_canonical"])]
    recs["federation_id"] = recs["prefix"].where(recs["prefix"].isin(known_federations - {UNKNOWN_FEDERATION}))
    recs["reason_category"] = recs["deletion_reason"].fillna("").map(classify_reason)
    recs["first_snapshot_id"] = recs["first_seen"]
    recs["last_snapshot_id"] = recs["last_seen"]
    recs["n_lists"] = recs["n_snapshots"]
    recs["date_quality"] = recs["deletion_date_quality"]
    for col in ("placeholder_regno", "in_latest_list"):
        recs[col] = recs[col].map({True: "true", False: "false"})
    if UNKNOWN_SPORT in set(recs["sport_id"]) and UNKNOWN_SPORT not in known_sports:
        sport_rows.append([UNKNOWN_SPORT, UNKNOWN_SPORT_NAME, "", None, None, "stable", None])
        sport_rows.sort(key=lambda r: r[0])
    obs = deleted[["snapshot_id", "deletion_record_id"]].drop_duplicates()
    obs["event_key"] = obs["deletion_record_id"].map(dict(zip(recs["deletion_record_id"], recs["event_key"])))
    obs = obs.sort_values(["snapshot_id", "event_key"])

    # ---------------- geometries ----------------
    assets, geo_sources = build_geo_assets(settings, refs, districts, municipalities)

    # ---------------- write ----------------
    columns = {name: cols for name, _table, cols in BUNDLE_TABLES}
    resource_rows = [
        [("true" if r[c] is True else "false" if r[c] is False else r[c]) for c in columns["source_resource.csv"]]
        for r in selection.resources
    ]
    payloads: dict[str, bytes] = {
        "source_resource.csv": _csv_bytes(columns["source_resource.csv"], resource_rows),
        "snapshot.csv": _csv_bytes(columns["snapshot.csv"], snapshot_rows),
        "district.csv": _csv_bytes(columns["district.csv"], district_rows),
        "municipality.csv": _csv_bytes(columns["municipality.csv"], municipality_rows),
        "settlement.csv": _csv_bytes(columns["settlement.csv"], settlement_rows),
        "sport_category.csv": _csv_bytes(columns["sport_category.csv"], sport_rows),
        "sport_snapshot_label.csv": _csv_bytes(columns["sport_snapshot_label.csv"], sport_label_rows),
        "federation.csv": _csv_bytes(columns["federation.csv"], fed_rows),
        "federation_snapshot_label.csv": _csv_bytes(columns["federation_snapshot_label.csv"], fed_label_rows),
        "registration_fact.csv": _frame_bytes(fact, columns["registration_fact.csv"]),
        "registration_event.csv": _frame_bytes(events, columns["registration_event.csv"]),
        "deletion_event.csv": _frame_bytes(recs, columns["deletion_event.csv"]),
        "deletion_observation.csv": _frame_bytes(obs, columns["deletion_observation.csv"]),
    }
    for asset in assets:
        payloads[f"geo/{'districts' if asset.level == 'district' else 'municipalities'}.geojson"] = asset.geojson.encode("utf-8")
    files = [
        {"name": name, "sha256": _sha256(data), "rows": (data.count(b"\n") - 1) if name.endswith(".csv") else None}
        for name, data in sorted(payloads.items())
    ]
    feature_counts = {
        ("geo/districts.geojson" if a.level == "district" else "geo/municipalities.geojson"): a.feature_count for a in assets
    }
    for f in files:
        if f["name"] in feature_counts:
            f["rows"] = feature_counts[f["name"]]
    content_hash = _sha256("\n".join(f"{f['name']}:{f['sha256']}" for f in files).encode())
    a_snaps = snaps[snaps["kind"] == "active"]
    statuses = [r["validation_status"] for r in selection.resources]
    counts = {
        "active_snapshots": int(len(a_snaps)),
        "deletion_lists": int((snaps["kind"] == "deleted").sum()),
        "registration_rows": int(len(fact)),
        "registration_keys": int(len(reg_key)),
        "entity_keys": int(len(entity_key)),
        "rows_without_valid_number": int((~active["regno_valid"]).sum()),
        "rows_unknown_category": unknown_rows,
        "deletion_list_rows": int(len(deleted)),
        "deletion_events": int(len(recs)),
        "sport_categories": int(sum(1 for r in sport_rows if r[0] != UNKNOWN_SPORT)),
        "federations": int(sum(1 for r in fed_rows if r[0] != UNKNOWN_FEDERATION)),
        "districts": len(district_rows),
        "municipalities": len(municipality_rows),
        "settlements": len(settlement_rows),
        "resources_total": len({r["resource_id"] for r in selection.resources}),
        "resources_accepted": len({r["resource_id"] for r in selection.resources if r["validation_status"] == "accepted"}),
        "resources_quarantined": statuses.count("quarantined"),
        "resources_reviewed_exclusion": statuses.count("reviewed_exclusion"),
        "resources_pending": statuses.count("pending"),
        "resources_missing": len({r["resource_id"] for r in selection.resources if r["validation_status"] == "missing"}),
    }
    for item in selection.quarantined:
        warnings.append({"code": "resource_excluded", "detail": f"{item['resource_id']}:{item['reason_code']}"})
    for item in selection.pending:
        warnings.append({"code": "resource_pending", "detail": f"{item['resource_id']}:{item['reason_code']}"})
    latest = a_snaps.sort_values(["sort_date", "snapshot_label"]).iloc[-1]
    ek_ref = {"archive": arch[-1].stem, "settlements_as_of": ek.data_as_of}
    manifest = {
        "bundle_format": BUNDLE_FORMAT,
        "revision_id": revision_id,
        "built_at": utc_now(),
        "input_manifest_hash": selection.input_manifest_hash,
        "resource_status_hash": selection.status_hash,
        "content_hash": content_hash,
        "rules": rules,
        "reference": {
            **reference,
            "ekatte": ek_ref,
            "boundaries": {"version": geo_sources[0]["boundaries_version"], "as_of": geo_sources[0]["reference_date"]},
        },
        "code": _git_state(),
        "counts": counts,
        "files": files,
        "geo_sources": geo_sources,
        "warnings": sorted(warnings, key=lambda w: (w["code"], w.get("detail", ""))),
        "data_mode": data_mode,
        "source": _source_info(settings, data_mode),
        "degraded": selection.degraded,
        "latest_active_label": str(latest["snapshot_label"]),
        "inputs": sorted(selection.pin, key=lambda p: p["snapshot_id"]),
    }
    tmp = out_root / f".{revision_id}.building"
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "geo").mkdir(parents=True)
    for name, data in payloads.items():
        (tmp / name).write_bytes(data)
    write_json_atomic(tmp / "manifest.json", manifest)
    if final_dir.exists():
        shutil.rmtree(final_dir)
    tmp.replace(final_dir)

    # ---------------- private catalogue names (never part of the bundle) ----------------
    if catalog_out is not None:
        excl_path = catalog_out.parent / "catalog_exclusions.csv"
        if not excl_path.exists():
            excl_path.write_text("registration_no,reason\n", encoding="utf-8")
        excluded = set(pd.read_csv(excl_path, dtype=str, keep_default_na=False)["registration_no"])
        names = valid.sort_values("seq").drop_duplicates(["registration_no", "name_rev"], keep="last")
        cat = pd.DataFrame(
            {
                "revision_id": revision_id,
                "reg_key": names["registration_no"].map(reg_key).astype(int),
                "name_rev": names["name_rev"].astype(int),
                "display_name": names["club_name"].where(~names["registration_no"].isin(excluded), ""),
                "withheld": names["registration_no"].isin(excluded),
            }
        ).sort_values(["reg_key", "name_rev"])
        tmp_cat = catalog_out.with_suffix(".tmp")
        cat.to_parquet(tmp_cat, index=False)
        tmp_cat.replace(catalog_out)
    say(
        log_tag,
        f"{counts['active_snapshots']} active snapshots, {counts['deletion_lists']} deletion lists, "
        f"{counts['registration_rows']} rows -> {revision_id}",
    )
    return BundleInfo(final_dir, revision_id, manifest)
