"""Checks that block publication of a bundle (structure, identity, balance, geography, privacy)."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from ..db.tables import BUNDLE_TABLES, ENUMS, FOREIGN_KEYS, PRIMARY_KEYS
from ..methodology import load_methodology

FORBIDDEN_COLUMN_NAMES = {
    "club_name",
    "display_name",
    "eik",
    "eik_norm",
    "registration_no",
    "regno",
    "address",
    "phone",
    "email",
    "representation",
    "deletion_reason",
    "seat",
    "legal_entity_id",
    "name_key",
    "matched_registration_no",
}
FORBIDDEN_COLUMN_TOKENS = {"eik", "phone", "email", "address", "representation", "seat"}
FORBIDDEN_COLUMN_SUBSTRINGS = ("club_name", "registration_no", "deletion_reason", "legal_entity")
# Official names of the NSI classifier: they are loaded from the EKATTE archive and cannot carry registry
# values, so they are checked for provenance (membership in the classifier), not against the index of
# sensitive registry values (villages named after people would otherwise match person names).
REFERENCE_FILES = {"district.csv", "municipality.csv", "settlement.csv"}
DEMOGRAPHIC_PARTS = ("population", "per_capita", "per_10k", "inhabitants", "census", "население", "жители")
GEO_PROPERTY_KEYS = {"code", "name"}


@dataclass
class Check:
    check_id: str
    passed: bool
    critical: bool = True
    detail: str = ""


def _read(path: Path) -> tuple[list[str], list[list[str]]]:
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


def forbidden_columns(columns: list[str]) -> list[str]:
    from sportatlas.privacy import load_policy

    exact = set(load_policy()["forbidden_column_names"]) | FORBIDDEN_COLUMN_NAMES
    bad = []
    for col in columns:
        low = col.lower()
        if (
            col in exact
            or low in exact
            or set(low.split("_")) & FORBIDDEN_COLUMN_TOKENS
            or any(part in low for part in FORBIDDEN_COLUMN_SUBSTRINGS)
        ):
            bad.append(col)
    return bad


def scan_values(distinct_values: set[str], text_for_tokens: str, index: dict | None) -> list[str]:
    """Scan distinct cell values (and digit runs of the whole text) for sensitive content."""
    from sportatlas.privacy import scan_text

    kinds: list[str] = []
    textual = "\n".join(sorted(v for v in distinct_values if v and not re.fullmatch(r"[\d.\-:TZ ]+", v)))
    kinds += [h["kind"] for h in scan_text(textual, index)]
    if index:
        tokens = set(re.findall(r"(?<![\dA-Za-z])\d{9,13}(?![\dA-Za-z])", text_for_tokens))
        kinds += ["registry_eik_value"] * len(tokens & index["eik"])
    return kinds


def verify_bundle(
    bundle_dir: Path,
    sensitive_index: dict | None = None,
    expected_counts: dict | None = None,
    current_latest_label: str | None = None,
    missing_resources_ok: bool = False,
    official_names: set[str] | None = None,
) -> list[Check]:
    """Return every check with its status. Any failed critical check must block publication."""
    checks: list[Check] = []
    add = lambda cid, ok, detail="", critical=True: checks.append(Check(cid, bool(ok), critical, detail))  # noqa: E731
    meth = load_methodology()
    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.exists():
        return [Check("manifest_present", False, True, "manifest.json is missing")]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # ---- structure ----
    bad_files = []
    for f in manifest["files"]:
        p = bundle_dir / f["name"]
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            bad_files.append(f["name"])
    expected_names = {name for name, _t, _c in BUNDLE_TABLES} | {"geo/districts.geojson", "geo/municipalities.geojson"}
    listed = {f["name"] for f in manifest["files"]}
    add(
        "files_match_manifest",
        not bad_files and listed == expected_names,
        f"{len(bad_files)} files differ; {len(expected_names ^ listed)} unexpected or missing",
    )
    if bad_files or listed != expected_names:
        return checks
    data: dict[str, tuple[list[str], list[list[str]]]] = {}
    for name, _table, cols in BUNDLE_TABLES:
        header, rows = _read(bundle_dir / name)
        data[name] = (header, rows)
        add(f"columns:{name}", header == cols, "header differs from the fixed column list")
    if not all(c.passed for c in checks):
        return checks
    col = lambda name, c: [r[data[name][0].index(c)] for r in data[name][1]]  # noqa: E731
    for name, keys in PRIMARY_KEYS.items():
        idx = [data[name][0].index(k) for k in keys]
        tuples = [tuple(r[i] for i in idx) for r in data[name][1]]
        add(f"primary_key:{name}", len(set(tuples)) == len(tuples), f"{len(tuples) - len(set(tuples))} duplicate keys")
    fk_bad = 0
    for child, ccol, parent, pcol in FOREIGN_KEYS:
        parents = set(col(parent, pcol))
        fk_bad += sum(1 for v in col(child, ccol) if v != "" and v not in parents)
    add("foreign_keys", fk_bad == 0, f"{fk_bad} dangling references")
    enum_bad = 0
    for name, cols in ENUMS.items():
        for c, allowed in cols.items():
            enum_bad += sum(1 for v in col(name, c) if v not in allowed)
    add("enumerations", enum_bad == 0, f"{enum_bad} values outside the allowed sets")

    # ---- identity & balance ----
    fact_h, fact_rows = data["registration_fact.csv"]
    i_snap, i_key = fact_h.index("snapshot_id"), fact_h.index("reg_key")
    keys_by_snap: dict[str, list[str]] = {}
    rows_by_snap: dict[str, int] = {}
    for r in fact_rows:
        rows_by_snap[r[i_snap]] = rows_by_snap.get(r[i_snap], 0) + 1
        if r[i_key] != "":
            keys_by_snap.setdefault(r[i_snap], []).append(r[i_key])
    dup = sum(len(v) - len(set(v)) for v in keys_by_snap.values())
    add("registration_key_unique_per_snapshot", dup == 0, f"{dup} duplicated keys inside a version")
    snap_h, snap_rows = data["snapshot.csv"]
    s = {c: snap_h.index(c) for c in snap_h}
    active = sorted((r for r in snap_rows if r[s["kind"]] == "active"), key=lambda r: int(r[s["seq"]]))
    add("has_main_register_version", len(active) >= 1, f"{len(active)} versions")
    count_bad = [r[s["snapshot_id"]] for r in active if int(r[s["row_count"]]) != rows_by_snap.get(r[s["snapshot_id"]], 0)]
    add("row_counts_match_snapshots", not count_bad, f"{len(count_bad)} versions with a row count mismatch")
    balance_bad = 0
    for prev, nxt in zip(active, active[1:]):
        a = set(keys_by_snap.get(prev[s["snapshot_id"]], []))
        b = set(keys_by_snap.get(nxt[s["snapshot_id"]], []))
        if len(keys_by_snap.get(nxt[s["snapshot_id"]], [])) != len(keys_by_snap.get(prev[s["snapshot_id"]], [])) + len(
            b - a
        ) - len(a - b):
            balance_bad += 1
    add("balance_consecutive_versions", balance_bad == 0, f"{balance_bad} pairs out of balance")
    no_key = sum(1 for r in fact_rows if r[i_key] == "")
    add(
        "rows_without_key_are_kept",
        no_key == manifest["counts"]["rows_without_valid_number"],
        f"{no_key} rows without a valid number are present with a null key",
    )

    # ---- geography ----
    n_d, n_m = len(data["district.csv"][1]), len(data["municipality.csv"][1])
    if expected_counts is None and manifest["data_mode"] == "portal":
        from sportatlas.common import load_config

        pins = load_config()["nsi"]["reference_pins"]
        expected_counts = {"districts": pins["district_count"], "municipalities": pins["municipality_count"]}
    if expected_counts:
        add(
            "reference_unit_counts",
            n_d == expected_counts["districts"] and n_m == expected_counts["municipalities"],
            f"{n_d} districts, {n_m} municipalities",
        )
    i_mun = fact_h.index("municipality_code")
    unknown_by_snap: dict[str, int] = {}
    for r in fact_rows:
        if r[i_mun] == "":
            unknown_by_snap[r[i_snap]] = unknown_by_snap.get(r[i_snap], 0) + 1
    threshold = float(meth["unknown_municipality_max_share"])
    over = [sid for sid, n in unknown_by_snap.items() if n / rows_by_snap[sid] > threshold]
    add("unknown_municipality_share", not over, f"{len(over)} versions above {threshold:.0%}")
    geo_ok, geo_detail = True, ""
    for fname, codes, level in (
        ("geo/districts.geojson", set(col("district.csv", "code")), "district"),
        ("geo/municipalities.geojson", set(col("municipality.csv", "code")), "municipality"),
    ):
        gj = json.loads((bundle_dir / fname).read_text(encoding="utf-8"))
        feats = gj.get("features", [])
        fcodes = [f["properties"].get("code") for f in feats]
        keys = set().union(*(set(f["properties"]) for f in feats)) if feats else set()
        types = {f["geometry"]["type"] for f in feats}
        if set(fcodes) != codes or len(fcodes) != len(set(fcodes)):
            geo_ok, geo_detail = False, f"{level}: codes differ from the reference table"
        elif keys - GEO_PROPERTY_KEYS:
            geo_ok, geo_detail = False, f"{level}: unexpected feature properties"
        elif not types <= {"Polygon", "MultiPolygon"}:
            geo_ok, geo_detail = False, f"{level}: unexpected geometry type"
        else:
            bbox = meth["geometry"]["bbox"]

            def walk(coords):
                if isinstance(coords[0], (int, float)):
                    yield coords
                else:
                    for c in coords:
                        yield from walk(c)

            for f in feats:
                for lon, lat in walk(f["geometry"]["coordinates"]):
                    if not (bbox["min_lon"] <= lon <= bbox["max_lon"] and bbox["min_lat"] <= lat <= bbox["max_lat"]):
                        geo_ok, geo_detail = False, f"{level}: coordinates outside the expected extent"
                        break
    add("geometry_assets", geo_ok, geo_detail)
    add(
        "geo_sources_documented",
        len(manifest.get("geo_sources", [])) == 2
        and all(
            g.get("archive_sha256") and g.get("attribution") and g.get("tolerance_m") is not None for g in manifest["geo_sources"]
        ),
    )

    # ---- categories ----
    i_sport = fact_h.index("sport_id")
    unknown_cat = sum(1 for r in fact_rows if r[i_sport] == "s000")
    add(
        "unknown_category_rows",
        unknown_cat <= int(meth["unknown_category_max_rows"]),
        f"{unknown_cat} rows without an established category",
    )

    # ---- deletions ----
    n_events, n_obs = len(data["deletion_event.csv"][1]), len(data["deletion_observation.csv"][1])
    add(
        "deletion_events_not_more_than_rows",
        n_events <= manifest["counts"]["deletion_list_rows"] and n_events <= max(n_obs, n_events),
        f"{n_events} events, {manifest['counts']['deletion_list_rows']} list rows",
    )
    observed = set(col("deletion_observation.csv", "event_key"))
    add("every_deletion_event_observed", observed == set(col("deletion_event.csv", "event_key")))

    # ---- content ----
    latest = max(active, key=lambda r: (r[s["sort_date"]], r[s["label"]]))[s["label"]] if active else ""
    if current_latest_label:
        ok = latest >= current_latest_label or missing_resources_ok or manifest["counts"]["resources_missing"] > 0
        add("latest_version_not_older_than_current", ok, f"candidate {latest} vs current {current_latest_label}")

    # ---- privacy ----
    bad_cols: list[str] = []
    demographic: list[str] = []
    for name, (header, _rows) in data.items():
        bad_cols += [f"{name}:{c}" for c in forbidden_columns(header)]
        demographic += [f"{name}:{c}" for c in header if any(p in c.lower() for p in DEMOGRAPHIC_PARTS)]
    add("no_forbidden_columns", not bad_cols, f"{len(bad_cols)} forbidden column names")
    add(
        "no_demographic_fields",
        not demographic and not any(p in json.dumps(manifest).lower() for p in DEMOGRAPHIC_PARTS),
        f"{len(demographic)} demographic column names",
    )
    findings: list[str] = []
    unofficial = 0
    for name, (header, rows) in data.items():
        distinct = {v for r in rows for v in r}
        text = (bundle_dir / name).read_text(encoding="utf-8")
        reference = name in REFERENCE_FILES
        for kind in scan_values(distinct, "" if reference else text, None if reference else sensitive_index):
            findings.append(f"{name}:{kind}")
        if reference and official_names is not None:
            i_name = header.index("name")
            unofficial += sum(1 for r in rows if r[i_name] not in official_names)
    for fname in ("geo/districts.geojson", "geo/municipalities.geojson"):
        gj = json.loads((bundle_dir / fname).read_text(encoding="utf-8"))
        distinct = {str(v) for f in gj["features"] for v in f["properties"].values()}
        findings += [f"{fname}:{k}" for k in scan_values(distinct, "", None)]
        if official_names is not None:
            unofficial += sum(1 for f in gj["features"] if f["properties"].get("name") not in official_names)
    findings += [f"manifest.json:{k}" for k in scan_values({json.dumps(manifest, ensure_ascii=False)}, "", sensitive_index)]
    if official_names is not None:
        add("reference_names_from_official_classifier", unofficial == 0, f"{unofficial} names are not in the classifier")
    add(
        "privacy_scan",
        not findings,
        f"{len(findings)} findings" + (f" ({', '.join(sorted(set(findings))[:5])})" if findings else ""),
    )
    add(
        "sensitive_index_available",
        sensitive_index is not None,
        "the raw cache is missing: only patterns and column names were checked",
        critical=False,
    )
    return checks


def build_sensitive_index(egov_raw: Path, pin: list[dict] | None = None) -> dict | None:
    """Index of sensitive values from every accepted raw file (kept in memory only)."""
    from sportatlas.parsing import parse_csv_bytes
    from sportatlas.privacy import build_sensitive_index as build

    frames = []
    for path in sorted((egov_raw / "resources").glob("*/*.csv")):
        try:
            frames.append(parse_csv_bytes(path.read_bytes()).df)
        except Exception:  # noqa: BLE001 - an unreadable raw file cannot contribute values
            continue
    return build(frames) if frames else None


def summarize(checks: list[Check]) -> dict:
    failed = [c for c in checks if not c.passed and c.critical]
    return {"total": len(checks), "failed_critical": len(failed), "checks": [asdict(c) for c in checks]}


def official_reference_names(nsi_raw: Path) -> set[str] | None:
    """Every official name (district, municipality, settlement) of the newest cached EKATTE archive."""
    import zipfile

    archives = sorted(nsi_raw.glob("ekatte_archive_*.zip"))
    if not archives:
        return None
    names: set[str] = set()
    with zipfile.ZipFile(archives[-1]) as zf:
        for member in ("ek_atte.json", "ek_obst.json", "ek_obl.json"):
            names |= {r["name"] for r in json.loads(zf.read(member).decode("utf-8")) if "name" in r}
    return names
