"""Baseline verification: rebuild a bundle on exactly the resource set of the finished analysis and
compare control values. Expected numbers come from files of the test suite and of the analysis
archive - never from the application code.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ..config import Settings
from .bundle_build import BundleInfo, build_bundle
from .bundle_verify import build_sensitive_index, official_reference_names, verify_bundle
from .inventory import load_reviewed, select_inputs
from .pipeline import run_pipeline
from .reference import ensure_reference
from .runtime import EtlError, say

CHANGE_FIELDS = [
    "name_rev",
    "settlement_code",
    "municipality_code",
    "district_code",
    "sport_id",
    "entity_key",
    "benefit",
    "registration_date",
]


def default_tables_dir() -> Path:
    from sportatlas.common import ROOT

    return Path(ROOT) / "reports" / "tables"


def default_expected_path() -> Path:
    return Path(__file__).resolve().parents[2] / "tests" / "baseline" / "baseline_expected.json"


def baseline_pin_from_manifest(tables_dir: Path) -> dict[str, str | None]:
    """resource_id -> sha256 of the accepted content (None for resources that were not accepted)."""
    pin: dict[str, str | None] = {}
    with open(tables_dir / "resource_manifest.csv", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["source"] != "data.egov.bg":
                continue
            pin[row["resource_id"]] = row["sha256"] if row["status"] == "accepted" else None
    return pin


def missing_from_cache(settings: Settings, pin: dict[str, str | None]) -> list[str]:
    from sportatlas.common import sha256_file

    missing = []
    for rid, sha in pin.items():
        if sha is None:
            continue
        path = settings.egov_raw / "resources" / rid / f"{sha[:16]}.csv"
        if not path.exists() or sha256_file(path) != sha:
            missing.append(rid)
    return missing


def build_pinned(settings: Settings, pin_manifest: Path, out_root: Path | None = None, log_tag: str = "baseline") -> BundleInfo:
    """``bundle build --pin-manifest``: build on an exact set of content versions in a separate work area."""
    data = json.loads(pin_manifest.read_text(encoding="utf-8"))
    pin = {str(r["resource_id"]): r.get("sha256") for r in data["resources"]}
    base = settings.work / "baseline"
    refs = ensure_reference(settings, offline=True, log_tag=log_tag)
    selection = select_inputs(settings, load_reviewed(), pin_override=pin)
    run_pipeline(settings, selection, base / "processed", base / "reports", log_tag=log_tag)
    return build_bundle(
        settings,
        refs,
        selection,
        base / "processed",
        base / "reports",
        out_root or base / "bundles",
        settings.bootstrap_source,
        catalog_out=None,
        log_tag=log_tag,
    )


def compute_controls(bundle_dir: Path) -> dict:
    """Control values computed from the bundle with pandas (independent of the SQL in the API)."""
    import pandas as pd

    read = lambda name: pd.read_csv(bundle_dir / name, dtype=str, keep_default_na=False)  # noqa: E731
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    snaps, fact = read("snapshot.csv"), read("registration_fact.csv")
    dele, mun, res = read("deletion_event.csv"), read("municipality.csv"), read("source_resource.csv")
    events = read("registration_event.csv")
    a = snaps[snaps["kind"] == "active"].assign(seq=lambda d: d["seq"].astype(int)).sort_values("seq")
    label = dict(zip(a["snapshot_id"], a["label"]))
    by_snap = {sid: g for sid, g in fact.groupby("snapshot_id")}

    def summary(sid: str) -> dict:
        d = by_snap[sid]
        return {
            "registrations": len(d),
            "entities": int(d.loc[d["entity_key"] != "", "entity_key"].nunique()),
            "entities_unknown": int((d["entity_key"] == "").sum()),
            "categories": int(d.loc[d["sport_id"] != "s000", "sport_id"].nunique()),
            "federations": int(d.loc[d["federation_id"] != "000", "federation_id"].nunique()),
            "districts": int(d.loc[d["district_code"] != "", "district_code"].nunique()),
            "municipalities": int(d.loc[d["municipality_code"] != "", "municipality_code"].nunique()),
            "unknown_geography": int((d["municipality_code"] == "").sum()),
        }

    latest_id = a["snapshot_id"].iloc[-1]
    latest = by_snap[latest_id]
    per_mun = latest[latest["municipality_code"] != ""].groupby("municipality_code")
    one_category = int((per_mun["sport_id"].nunique() == 1).sum())
    transitions = []
    ids = list(a["snapshot_id"])
    for prev, nxt in zip(ids, ids[1:]):
        p = by_snap[prev][by_snap[prev]["reg_key"] != ""].set_index("reg_key")
        n = by_snap[nxt][by_snap[nxt]["reg_key"] != ""].set_index("reg_key")
        common = p.index.intersection(n.index)
        changed = (p.loc[common, CHANGE_FIELDS] != n.loc[common, CHANGE_FIELDS]).any(axis=1)
        transitions.append(
            {
                "from_label": label[prev],
                "to_label": label[nxt],
                "appeared": len(n.index.difference(p.index)),
                "disappeared": len(p.index.difference(n.index)),
                "changed": int(changed.sum()),
                "unchanged": int((~changed).sum()),
            }
        )
    reg_month = events.loc[events["registration_date"] != "", "registration_date"].str[:7].value_counts().to_dict()
    ok = dele[dele["date_quality"] == "ok"]
    del_month = ok["deletion_date"].str[:7].value_counts().to_dict()
    district_series = {}
    for sid in ids:
        d = by_snap[sid]
        g = d[d["district_code"] != ""].groupby("district_code")
        ent = d[(d["district_code"] != "") & (d["entity_key"] != "")].groupby("district_code")["entity_key"].nunique()
        for code, n in g.size().items():
            district_series[(label[sid], code)] = (int(n), int(ent.get(code, 0)))
    excluded = res[res["validation_status"].isin(["quarantined", "reviewed_exclusion"])]["resource_id"].nunique()
    return {
        "counts": {
            "active_snapshots": len(a),
            "deletion_lists": int((snaps["kind"] == "deleted").sum()),
            "quarantined_or_excluded": int(excluded),
        },
        "latest_label": label[latest_id],
        "summaries": {label[sid]: summary(sid) for sid in ids},
        "geography_latest": {
            "districts": len(read("district.csv")),
            "municipalities_total": len(mun),
            "municipalities_with": int(per_mun.ngroups),
            "municipalities_without": int(len(mun) - per_mun.ngroups),
            "municipalities_one_category": one_category,
            "per_municipality": per_mun.size().to_dict(),
        },
        "deletions": {
            "list_rows": manifest["counts"]["deletion_list_rows"],
            "unique": len(dele),
            "in_latest_list": int((dele["in_latest_list"] == "true").sum()),
            "reliable_date": len(ok),
        },
        "transitions": transitions,
        "registrations_by_month": reg_month,
        "deletions_by_month": del_month,
        "district_series": district_series,
    }


def compare_controls(controls: dict, expected: dict, tables_dir: Path) -> list[tuple[str, bool, str]]:
    """Return (check, passed, detail) for every control value and regression table."""
    out: list[tuple[str, bool, str]] = []

    def check(name: str, got, want) -> None:
        out.append((name, got == want, f"got {got}, expected {want}"))

    for key, want in expected["counts"].items():
        check(f"AC-01 {key}", controls["counts"][key], want)
    lat = expected["latest"]
    check("AC-01 latest label", controls["latest_label"], lat["label"])
    s = controls["summaries"][controls["latest_label"]]
    for key in ("registrations", "entities", "categories", "federations"):
        check(f"AC-01 latest {key}", s[key], lat[key])
    geo, want_geo = controls["geography_latest"], expected["geography_latest"]
    for key in (
        "districts",
        "municipalities_total",
        "municipalities_with",
        "municipalities_without",
        "municipalities_one_category",
    ):
        check(f"AC-02 {key}", geo[key], want_geo[key])
    check("AC-02 unknown geography in latest", s["unknown_geography"], want_geo["unknown_geography"])
    cap = want_geo["capital_municipality"]
    check("AC-02 capital municipality", geo["per_municipality"].get(cap["code"]), cap["registrations"])
    ch = expected["change"]
    sa, sb = controls["summaries"][ch["a"]], controls["summaries"][ch["b"]]
    check("AC-03 registrations A", sa["registrations"], ch["registrations_a"])
    check("AC-03 registrations B", sb["registrations"], ch["registrations_b"])
    check("AC-03 delta", sb["registrations"] - sa["registrations"], ch["delta"])
    check("AC-03 delta pct", round(100 * (sb["registrations"] - sa["registrations"]) / sa["registrations"], 2), ch["delta_pct"])
    check("AC-03 municipalities A", sa["municipalities"], ch["municipalities_a"])
    check("AC-03 municipalities B", sb["municipalities"], ch["municipalities_b"])
    for key, want in expected["deletions"].items():
        check(f"AC-06 deletions {key}", controls["deletions"][key], want)

    def table(name: str) -> list[dict]:
        with open(tables_dir / name, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    want_tr = {
        (r["from_label"], r["to_label"]): {k: int(r[k]) for k in ("appeared", "disappeared", "changed", "unchanged")}
        for r in table("snapshot_transitions.csv")
    }
    got_tr = {
        (t["from_label"], t["to_label"]): {k: t[k] for k in ("appeared", "disappeared", "changed", "unchanged")}
        for t in controls["transitions"]
    }
    diff = [k for k in want_tr if got_tr.get(k) != want_tr[k]]
    out.append(
        (
            "regression transitions vs snapshot_transitions.csv",
            not diff and len(got_tr) == len(want_tr),
            f"{len(want_tr)} pairs, {len(diff)} differ"
            + (f" (first: {diff[0]} got {got_tr.get(diff[0])} expected {want_tr[diff[0]]})" if diff else ""),
        )
    )
    summ = table("snapshot_summary.csv")
    bad = [
        r["snapshot_label"]
        for r in summ
        if controls["summaries"].get(r["snapshot_label"], {}).get("registrations") != int(r["registry_records"])
        or controls["summaries"][r["snapshot_label"]]["entities"] != int(r["legal_entities_distinct"])
        or controls["summaries"][r["snapshot_label"]]["categories"] != int(r["sports_canonical"])
        or controls["summaries"][r["snapshot_label"]]["municipalities"] != int(r["municipalities_with_records"])
    ]
    out.append(
        (
            "regression series vs snapshot_summary.csv",
            not bad and len(summ) == len(controls["summaries"]),
            f"{len(summ)} versions, {len(bad)} differ" + (f" (first: {bad[0]})" if bad else ""),
        )
    )
    dist = table("q2_district_counts_by_snapshot.csv")
    known = [r for r in dist if r["district_code"] != "unknown"]
    bad_d = [
        r
        for r in known
        if controls["district_series"].get((r["snapshot_label"], r["district_code"]), (0, 0))
        != (int(r["records"]), int(r["legal_entities"]))
    ]
    nonzero = sum(1 for r in known if int(r["records"]) > 0)
    out.append(
        (
            "regression districts vs q2_district_counts_by_snapshot.csv",
            not bad_d and nonzero == len(controls["district_series"]),
            f"{len(known)} rows, {len(bad_d)} differ",
        )
    )
    reg = table("registration_event_summary.csv")
    bad_r = [
        r["month"]
        for r in reg
        if controls["registrations_by_month"].get(r["month"], 0) != int(r["registrations_observed_in_any_snapshot"])
    ]
    total_r = sum(int(r["registrations_observed_in_any_snapshot"]) for r in reg)
    out.append(
        (
            "regression registrations vs registration_event_summary.csv",
            not bad_r and total_r == sum(controls["registrations_by_month"].values()),
            f"{len(reg)} months, {len(bad_r)} differ",
        )
    )
    dele = table("deletion_event_summary.csv")
    bad_x = [r["month"] for r in dele if controls["deletions_by_month"].get(r["month"], 0) != int(r["deletion_records_dated"])]
    out.append(
        (
            "regression deletions vs deletion_event_summary.csv",
            not bad_x and sum(int(r["deletion_records_dated"]) for r in dele) == sum(controls["deletions_by_month"].values()),
            f"{len(dele)} months, {len(bad_x)} differ",
        )
    )
    return out


def baseline_bundle(settings: Settings, tables_dir: Path, log_tag: str = "baseline") -> BundleInfo | None:
    """Build (or reuse) the baseline bundle; ``None`` when the local cache does not hold the baseline."""
    pin = baseline_pin_from_manifest(tables_dir)
    missing = missing_from_cache(settings, pin)
    if missing:
        say(
            log_tag,
            f"SKIPPED: {len(missing)} baseline resources are not in the local cache with the same hash "
            "(a fresh download may legitimately differ from the analysed set)",
        )
        return None
    pin_path = settings.work / "baseline" / "baseline_pin.json"
    pin_path.parent.mkdir(parents=True, exist_ok=True)
    pin_path.write_text(
        json.dumps({"resources": [{"resource_id": k, "sha256": v} for k, v in sorted(pin.items())]}, indent=1), encoding="utf-8"
    )
    return build_pinned(settings, pin_path, log_tag=log_tag)


def verify_baseline(settings: Settings, tables_dir: Path | None = None, expected_path: Path | None = None) -> int:
    tables_dir = tables_dir or default_tables_dir()
    expected_path = expected_path or default_expected_path()
    if not (tables_dir / "resource_manifest.csv").exists() or not expected_path.exists():
        raise EtlError(
            "baseline_files_missing",
            "the analysis tables or the expected values are not available",
            "run from the repository (or mount data-analysis/reports/tables and backend/tests/baseline)",
        )
    info = baseline_bundle(settings, tables_dir)
    if info is None:
        return 0
    checks = verify_bundle(
        info.path, build_sensitive_index(settings.egov_raw), official_names=official_reference_names(settings.nsi_raw)
    )
    failed_struct = [c for c in checks if c.critical and not c.passed]
    say("baseline", f"bundle {info.revision_id}: {len(checks)} structural checks, {len(failed_struct)} failed")
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    results = compare_controls(compute_controls(info.path), expected, tables_dir)
    for name, passed, detail in results:
        say("baseline", f"{'ok  ' if passed else 'FAIL'} {name}: {detail}")
    failed = [r for r in results if not r[1]]
    say("baseline", f"{len(results) - len(failed)}/{len(results)} control checks passed")
    return 1 if failed or failed_struct else 0
