#!/usr/bin/env python3
"""Offline step 1: manifest, timeline, profiling, schema history, quality checks, clean private tables.

Inputs : data/raw/private (portal resources + local reference files)
Outputs: reports/tables/{resource_manifest,snapshot_timeline,profiling_summary,file_profile,
         schema_history,quality_checks,control_values}.csv, reports/private/quarantine_rows.csv,
         data/processed/private/{active_long,deleted_long}.parquet
"""
import json
from datetime import date

import pandas as pd

import _bootstrap  # noqa: F401
from sportatlas.common import (EGOV_RAW, PROCESSED_PRIVATE, REPORTS_PRIVATE, TABLES_DIR, ensure_dirs, load_config)
from sportatlas.normalize import eik_check, normalize_benefit, parse_registry_date, split_registration_no
from sportatlas.parsing import (ACTIVE_CANONICAL, DELETED_CANONICAL, analysis_snapshots, clean_text, load_inventory,
                                parse_csv_bytes, read_snapshot)
from sportatlas.profiling import SENSITIVE_COLUMNS, period_bounds, profile_column, typed_checks
from sportatlas.titles import ACTIVE, DELETED

MANIFEST_COLUMNS = [
    "source", "dataset_id", "resource_id", "resource_uri", "title", "type", "snapshot_date", "snapshot_precision",
    "source_of_date", "published_at", "modified_at", "retrieved_at", "download_url", "format", "detected_format",
    "sha256", "bytes", "http_status", "status", "error", "license", "n_rows", "n_cols", "content_version",
    "portal_resource_version", "portal_versions_list", "duplicate_of", "used_in_analysis", "snapshot_id",
    "date_evidence_min", "date_evidence_max", "date_check", "api_rows_crosscheck",
]


def build_clean_tables(snaps):
    """Parse every analysis snapshot once; return per-snapshot parse info and clean long tables."""
    parsed_info, active_frames, deleted_frames, column_profiles, flag_frames = {}, [], [], [], []
    for item in snaps:
        parsed, df = read_snapshot(item)
        kind = "active" if item["type"] == ACTIVE else "deleted"
        wanted = ACTIVE_CANONICAL if kind == "active" else DELETED_CANONICAL
        for col in wanted:
            prof = profile_column(df[col], col)
            prof.update({"snapshot_id": item["snapshot_id"], "resource_id": item["resource_id"], "kind": kind,
                         "sensitivity": "sensitive" if col in SENSITIVE_COLUMNS else "non-personal/restricted"})
            column_profiles.append(prof)
        counters, flags = typed_checks(df, kind, item["snapshot_label"], item["snapshot_precision"])
        flags.insert(0, "snapshot_id", item["snapshot_id"])
        flag_frames.append(flags)
        parsed_info[item["snapshot_id"]] = {"parsed": parsed, "counters": counters, "n_rows": len(df)}

        clean = pd.DataFrame({"snapshot_id": df["snapshot_id"], "snapshot_row_id": df["snapshot_row_id"]})
        clean["registration_no"] = df["registration_no"].fillna("").map(clean_text)
        parts = clean["registration_no"].map(split_registration_no)
        clean["prefix"] = parts.map(lambda p: p[0])
        clean["regno_valid"] = clean["prefix"].notna()
        clean["club_name"] = df["club_name"].fillna("").map(clean_text)
        clean["seat"] = df["seat"].fillna("").map(clean_text)
        clean["sport"] = df["sport"].fillna("").map(clean_text)
        clean["has_representation"] = df["representation"].fillna("").map(clean_text) != ""
        if kind == "active":
            d = df["registration_date"].fillna("").map(parse_registry_date)
            clean["registration_date"] = d.map(lambda p: p[0])
            clean["municipality"] = df["municipality"].fillna("").map(clean_text)
            clean["district"] = df["district"].fillna("").map(clean_text)
            clean["eik"] = df["eik"].fillna("").map(clean_text)
            clean["eik_status"] = clean["eik"].map(eik_check)
            b = df["benefit_type"].fillna("").map(normalize_benefit)
            clean["benefit_raw"] = df["benefit_type"].fillna("").map(clean_text)
            clean["benefit"] = b.map(lambda p: p[0])
            clean["federation_name"] = df["federation_name"].fillna("").map(clean_text)
            clean["federation_admission"] = df["federation_admission"].fillna("").map(clean_text)
            clean["osk_membership"] = df["osk_membership"].fillna("").map(clean_text)
            clean["certificate_no"] = df["certificate_no"].fillna("").map(clean_text)
            # contact fields: keep presence only (data minimisation); <NA> = column not in this schema
            for col in ("phone", "email", "address"):
                clean[f"has_{col}"] = (
                    pd.NA if df[col].isna().all() else df[col].fillna("").map(clean_text) != ""
                )
            active_frames.append(clean)
        else:
            d = df["deletion_date"].fillna("").map(parse_registry_date)
            clean["deletion_date"] = d.map(lambda p: p[0])
            clean["deletion_reason"] = df["deletion_reason"].fillna("").map(clean_text)
            deleted_frames.append(clean)
    return (parsed_info, pd.concat(active_frames, ignore_index=True), pd.concat(deleted_frames, ignore_index=True),
            pd.DataFrame(column_profiles), pd.concat(flag_frames, ignore_index=True))


def main() -> int:
    ensure_dirs()
    cfg = load_config()
    inventory = load_inventory()
    snaps = analysis_snapshots(inventory)
    snap_by_res = {s["resource_id"]: s for s in snaps}
    parsed_info, active, deleted, col_prof, flags = build_clean_tables(snaps)
    cross_path = EGOV_RAW / "state" / "api_crosscheck.json"
    cross = json.loads(cross_path.read_text(encoding="utf-8")) if cross_path.exists() else {}

    # ---------- manifest ----------
    rows = []
    for item in inventory:
        snap = snap_by_res.get(item["resource_id"]) if item.get("is_latest_content") else None
        info = parsed_info.get(snap["snapshot_id"]) if snap else None
        row = {**item, "snapshot_date": item.get("snapshot_label"), "format": item.get("declared_format"),
               "used_in_analysis": bool(snap), "snapshot_id": snap["snapshot_id"] if snap else None}
        if item["source"] == "local_reference" and not snap and item["status"] == "accepted":
            same = [i["resource_id"] for i in inventory if i["source"] != "local_reference" and i.get("sha256") == item["sha256"]]
            row["duplicate_of"] = same[0] if same else None
        if item.get("path"):
            p = info["parsed"] if info else parse_csv_bytes(open(item["path"], "rb").read())
            row.update({"detected_format": f"CSV;{p.encoding};bom={p.has_bom};{p.line_terminator}",
                        "n_rows": p.records_total, "n_cols": len(p.header)})
        elif item["status"] == "quarantined":
            row["detected_format"] = "see error"
        if info:
            c = info["counters"]
            start, end = period_bounds(item["snapshot_label"], item["snapshot_precision"])
            row["date_evidence_min"], row["date_evidence_max"] = c["date_min"], c["date_max"]
            checks = []
            if c["date_max"] and c["date_max"] > end.isoformat():
                checks.append("event_date_after_title_period")
            if c["date_max"] and item["snapshot_precision"] == "month" and c["date_max"] < start.isoformat():
                checks.append("latest_event_before_title_month")
            pub = (item.get("published_at") or "")[:10]
            if pub and pub < start.isoformat():
                checks.append("published_before_title_period")
            row["date_check"] = "|".join(checks) if checks else "consistent"
        cc = cross.get(item["resource_id"])
        if cc and cc.get("api_rows_incl_header") is not None:
            row["api_rows_crosscheck"] = "match" if cc["api_rows_incl_header"] - 1 == cc["csv_rows"] else "MISMATCH"
        rows.append(row)
    manifest = pd.DataFrame(rows).reindex(columns=MANIFEST_COLUMNS)
    manifest["_k"] = manifest["resource_id"].map(lambda r: (0, int(r)) if r.isdigit() else (1, 0))
    manifest = manifest.sort_values(["_k", "content_version"]).drop(columns="_k")
    manifest.to_csv(TABLES_DIR / "resource_manifest.csv", index=False)

    # ---------- timeline ----------
    labels = sorted({(s["snapshot_sort_date"], s["snapshot_label"], s["snapshot_precision"]) for s in snaps})
    quarantined = [i for i in inventory if i["status"] == "quarantined"]
    tl, prev_active_date = [], None
    for sort_date, label, precision in labels:
        a = next((s for s in snaps if s["type"] == ACTIVE and s["snapshot_label"] == label), None)
        d = next((s for s in snaps if s["type"] == DELETED and s["snapshot_label"] == label), None)
        q = [i for i in quarantined if i.get("snapshot_label") == label]
        row = {"snapshot_label": label, "precision": precision, "sort_date": sort_date, "year": int(label[:4]),
               "active_resource_id": a["resource_id"] if a else None,
               "active_rows": parsed_info[a["snapshot_id"]]["n_rows"] if a else None,
               "active_published_at": a.get("published_at") if a else None,
               "active_identical_to": a.get("identical_to") if a else None,
               "deleted_resource_id": d["resource_id"] if d else None,
               "deleted_rows": parsed_info[d["snapshot_id"]]["n_rows"] if d else None,
               "deleted_published_at": d.get("published_at") if d else None,
               "pair_status": "both" if a and d else ("active_only" if a else "deleted_only"),
               "quarantined_resources": "|".join(f"{i['resource_id']}:{i['type']}" for i in q)}
        if a:
            cur = date.fromisoformat(sort_date)
            row["days_since_prev_active"] = (cur - prev_active_date).days if prev_active_date else None
            prev_active_date = cur
        tl.append(row)
    timeline = pd.DataFrame(tl)
    timeline.to_csv(TABLES_DIR / "snapshot_timeline.csv", index=False)

    # month coverage (which calendar months have at least one active / deleted snapshot)
    months = pd.period_range(labels[0][1][:7], labels[-1][1][:7], freq="M")
    act_m = {s["snapshot_label"][:7] for s in snaps if s["type"] == ACTIVE}
    del_m = {s["snapshot_label"][:7] for s in snaps if s["type"] == DELETED}
    cov = pd.DataFrame({"month": [str(m) for m in months]})
    cov["has_active_snapshot"] = cov["month"].isin(act_m)
    cov["has_deleted_snapshot"] = cov["month"].isin(del_m)
    cov.to_csv(TABLES_DIR / "month_coverage.csv", index=False)

    # ---------- file profile + schema history ----------
    fp, sh, prev_schema = [], [], {}
    for s in snaps:
        info = parsed_info[s["snapshot_id"]]
        p, c = info["parsed"], info["counters"]
        kind = "active" if s["type"] == ACTIVE else "deleted"
        fp.append({"snapshot_id": s["snapshot_id"], "resource_id": s["resource_id"], "kind": kind,
                   "encoding": p.encoding, "bom": p.has_bom, "extra_bom_in_header": p.extra_bom_in_header,
                   "delimiter": ",", "quoting": "all fields double-quoted", "line_terminator": p.line_terminator,
                   "physical_lines": p.physical_lines, "records_parsed": p.records_total,
                   "blank_records": p.blank_records, "wrong_width_records": p.wrong_width_records,
                   "multiline_records": p.multiline_records, "rows_after_processing": info["n_rows"],
                   "n_cols": len(p.header), "unknown_columns": "|".join(p.unknown_columns),
                   "date_formats": json.dumps(c["date_formats"], ensure_ascii=False),
                   "event_date_min": c["date_min"], "event_date_max": c["date_max"],
                   **{k: v for k, v in c.items() if isinstance(v, int)}})
        header = tuple(p.header)
        prev = prev_schema.get(kind)
        change = "first_observed" if prev is None else "same"
        added = removed = ""
        if prev is not None and prev != header:
            added = "|".join(h for h in header if h not in prev)
            removed = "|".join(h for h in prev if h not in header)
            common_prev = [h for h in prev if h in header]
            common_new = [h for h in header if h in prev]
            change = "columns_changed" + ("+reordered" if common_prev != common_new else "")
        date_fmt = "|".join(sorted(k for k in c["date_formats"] if k != "empty"))
        sh.append({"snapshot_id": s["snapshot_id"], "kind": kind, "snapshot_label": s["snapshot_label"],
                   "n_cols": len(header), "columns": " | ".join(header), "change_vs_previous": change,
                   "columns_added": added, "columns_removed": removed,
                   "extra_bom_in_header": p.extra_bom_in_header, "date_format": date_fmt})
        prev_schema[kind] = header
    schema = pd.DataFrame(sh)
    for kind in ("active", "deleted"):
        m = schema["kind"] == kind
        sig = schema.loc[m, "columns"] + "#" + schema.loc[m, "date_format"] + "#" + schema.loc[m, "extra_bom_in_header"].astype(str)
        schema.loc[m, "schema_variant"] = [f"{kind[0].upper()}{n}" for n in (pd.factorize(sig)[0] + 1)]
    schema.to_csv(TABLES_DIR / "schema_history.csv", index=False)
    file_profile = pd.DataFrame(fp).fillna({"unknown_columns": ""})
    file_profile.to_csv(TABLES_DIR / "file_profile.csv", index=False)
    col_prof.to_csv(TABLES_DIR / "profiling_summary.csv", index=False)

    # ---------- control values for the local reference files ----------
    ctrl = []
    expected = {"active": {"rows": 4487, "cols": 17, "distinct_registration_no": 4487, "distinct_eik": 4481,
                           "distinct_sport": 109, "distinct_district": 28},
                "deleted": {"rows": 725, "cols": 7, "distinct_registration_no": 603, "distinct_sport": 46}}
    for item in inventory:
        if item["source"] != "local_reference" or not item.get("path"):
            continue
        kind = "active" if item["type"] == ACTIVE else "deleted"
        p = parse_csv_bytes(open(item["path"], "rb").read())
        df = p.df
        d = lambda col: int(df[col].map(clean_text).replace("", pd.NA).dropna().nunique())  # noqa: E731
        obs = {"rows": len(df), "cols": len(p.header), "distinct_registration_no": d("Регистрационен № на СК"),
               "distinct_sport": d("Спорт/сходни спортове")}
        if kind == "active":
            obs.update({"distinct_eik": d("ЕИК"), "distinct_district": d("наименование на област")})
        for k, exp in expected[kind].items():
            ctrl.append({"file_kind": kind, "metric": k, "expected": exp, "observed": obs[k], "match": obs[k] == exp})
        portal_same = [i["resource_id"] for i in inventory if i["source"] != "local_reference" and i.get("sha256") == item["sha256"]]
        ctrl.append({"file_kind": kind, "metric": "sha256_equals_portal_resource", "expected": "identical bytes",
                     "observed": portal_same[0] if portal_same else "no identical portal resource",
                     "match": bool(portal_same)})
    pd.DataFrame(ctrl).to_csv(TABLES_DIR / "control_values.csv", index=False)

    # ---------- machine-readable quality checks ----------
    checks = []
    def add(check_id, scope, passed, observed, expectation, severity="error"):
        checks.append({"check_id": check_id, "scope": scope, "passed": bool(passed), "observed": observed,
                       "expectation": expectation, "severity": severity})
    for r in ctrl:
        add(f"control_{r['file_kind']}_{r['metric']}", "local_reference", r["match"], r["observed"], r["expected"])
    for f in fp:
        sid = f["snapshot_id"]
        add("no_wrong_width_records", sid, f["wrong_width_records"] == 0, f["wrong_width_records"], 0)
        add("no_blank_records", sid, f["blank_records"] == 0, f["blank_records"], 0, "warning")
        add("no_unknown_columns", sid, f["unknown_columns"] == "", f["unknown_columns"], "", "error")
        add("rows_in_equals_rows_out", sid, f["records_parsed"] == f["rows_after_processing"],
            f"{f['records_parsed']}->{f['rows_after_processing']}", "equal")
        add("registration_no_well_formed", sid, f["registration_no_malformed"] == 0, f["registration_no_malformed"], 0, "warning")
        date_col = "registration_date" if f["kind"] == "active" else "deletion_date"
        add("event_dates_parsed", sid, f[f"{date_col}_unparsed"] == 0, f[f"{date_col}_unparsed"], 0)
        add("event_dates_not_after_snapshot", sid, f[f"{date_col}_after_snapshot_period"] == 0,
            f[f"{date_col}_after_snapshot_period"], 0, "warning")
        add("single_date_format", sid, len(json.loads(f["date_formats"])) == 1, f["date_formats"], "one layout", "warning")
        if f["kind"] == "active":
            add("registration_no_unique", sid, f["registration_no_duplicated_in_file"] == 0, f["registration_no_duplicated_in_file"], 0)
            bad = sum(f.get(k, 0) for k in ("eik_empty", "eik_short", "eik_len10", "eik_bad_checksum", "eik_non_numeric", "eik_bad_length"))
            add("eik_valid", sid, bad == 0, bad, 0, "warning")
    for _, r in manifest.iterrows():
        if r["api_rows_crosscheck"] == "MISMATCH":
            add("api_rows_equal_csv_rows", r["resource_id"], False, "mismatch", "equal")
    add("api_rows_equal_csv_rows_all", "portal", (manifest["api_rows_crosscheck"] == "MISMATCH").sum() == 0,
        int((manifest["api_rows_crosscheck"] == "match").sum()), "all compared resources match")
    qc = pd.DataFrame(checks)
    qc.to_csv(TABLES_DIR / "quality_checks.csv", index=False)

    # ---------- private outputs ----------
    PROCESSED_PRIVATE.mkdir(parents=True, exist_ok=True)
    order = {s["snapshot_id"]: i for i, s in enumerate(snaps)}
    meta = pd.DataFrame([{"snapshot_id": s["snapshot_id"], "kind": "active" if s["type"] == ACTIVE else "deleted",
                          "snapshot_label": s["snapshot_label"], "precision": s["snapshot_precision"],
                          "sort_date": s["snapshot_sort_date"],
                          "period_start": period_bounds(s["snapshot_label"], s["snapshot_precision"])[0].isoformat(),
                          "period_end": period_bounds(s["snapshot_label"], s["snapshot_precision"])[1].isoformat(),
                          "resource_id": s["resource_id"],
                          "sha256": s["sha256"], "identical_to": s.get("identical_to"),
                          "published_at": s.get("published_at"), "seq": order[s["snapshot_id"]]} for s in snaps])
    meta.to_csv(PROCESSED_PRIVATE / "snapshots.csv", index=False)
    active.to_parquet(PROCESSED_PRIVATE / "active_long.parquet", index=False)
    deleted.to_parquet(PROCESSED_PRIVATE / "deleted_long.parquet", index=False)
    flags.to_csv(REPORTS_PRIVATE / "quarantine_rows.csv", index=False)

    failed = qc[~qc["passed"]]
    print(f"profile: inventory={len(inventory)} analysis_snapshots={len(snaps)} "
          f"(active={sum(s['type'] == ACTIVE for s in snaps)}, deleted={sum(s['type'] == DELETED for s in snaps)}) "
          f"active_rows={len(active)} deleted_rows={len(deleted)}")
    print(f"quality checks: {len(qc)} total, {len(failed)} failed "
          f"({int((failed['severity'] == 'error').sum())} errors, {int((failed['severity'] == 'warning').sum())} warnings); "
          f"flagged rows={len(flags)}")
    print("control values:", "ALL MATCH" if all(r["match"] for r in ctrl) else "DIFFERENCES - see control_values.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
