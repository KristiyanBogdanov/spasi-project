"""CSV export of aggregate reports (FR-X02): the whole report, machine-readable numbers, metadata columns.

UTF-8 with BOM, comma separated, CRLF line ends, RFC 4180 quoting. Text cells that could be read as a
formula by a spreadsheet get a leading apostrophe. There is no export of the catalogue.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
META_COLUMNS = [
    "snapshot_label",
    "snapshot_precision",
    "snapshot_b_label",
    "unit",
    "filters",
    "dataset_revision",
    "methodology_version",
    "source",
    "geo_reference",
]


def safe_cell(value: Any) -> Any:
    """Numbers stay numbers; risky text is neutralised (CSV/formula injection)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def geo_reference(rev_manifest: dict[str, Any]) -> str:
    ref = rev_manifest.get("reference", {})
    ek, bd = ref.get("ekatte", {}), ref.get("boundaries", {})
    return f"НСИ: ЕКАТТЕ {ek.get('archive', '')}; граници {bd.get('version', '')} (към {bd.get('as_of', '')})"


def _meta(payload: dict[str, Any], manifest: dict[str, Any]) -> list[Any]:
    snap = payload.get("snapshot") or payload.get("a") or {}
    b = payload.get("b") or {}
    src = payload.get("source") or {}
    filters = {k: v for k, v in (payload.get("filters") or {}).items() if v}
    for key in ("level", "district", "kind", "ids", "dim", "granularity", "type", "range"):
        if payload.get(key):
            filters[key] = payload[key]
    return [
        snap.get("label", ""),
        snap.get("precision", ""),
        b.get("label", ""),
        payload.get("unit") or "",
        json.dumps(filters, ensure_ascii=False, sort_keys=True),
        payload["dataset_revision"],
        payload["methodology_version"],
        f"{src.get('publisher') or ''}; {src.get('license') or ''}; {src.get('dataset_url') or ''}",
        geo_reference(manifest),
    ]


def render(columns: list[str], rows: list[list[Any]], payload: dict[str, Any], manifest: dict[str, Any]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(columns + META_COLUMNS)
    meta = [safe_cell(v) for v in _meta(payload, manifest)]
    for row in rows:
        writer.writerow([safe_cell(v) for v in row] + meta)
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


def filename(report: str, payload: dict[str, Any]) -> str:
    snap = payload.get("snapshot") or payload.get("a") or {}
    label = snap.get("label") or "all"
    if payload.get("b"):
        label += "_" + payload["b"]["label"]
    return f"sportatlas_{report}_{label}_{payload['dataset_revision']}.csv"


# ------------------------------------------------------------------------------------------------
# Flatteners: payload -> (columns, rows). The schema of every report is fixed here and documented.
# ------------------------------------------------------------------------------------------------
def _rank(payload_rows: list[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    cols = ["id", "name", "registrations", "legal_entities", "share_pct"]
    return cols, [[r["id"], r["name"], r["registrations"], r["entities"], r["share"]] for r in payload_rows]


def overview_sports(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _rank(p["data"]["top_sports"])


def overview_districts(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _rank(p["data"]["top_districts"])


def _history_rows(data: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    cols = ["series_id", "series_name", "period", "version_label", "version_precision", "value", "status", "flags"]
    rows = []
    for s in data["series"]:
        for pt in s["points"]:
            rows.append(
                [s["id"], s["name"], pt["period"], pt["label"], pt["precision"], pt["value"], pt["status"], "|".join(pt["flags"])]
            )
    return cols, rows


def overview_history(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _history_rows(p["data"]["history"])


def history(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _history_rows(p["data"])


def regions(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    two = p.get("b") is not None
    cols = ["code", "name", "parent_code", "value", "status", "share_pct"]
    if two:
        cols += ["value_a", "value_b", "delta", "delta_pct", "delta_pct_status"]
    rows = []
    for r in p["data"]:
        row = [r["code"], r["name"], r["parent_code"], r["value"], r["status"], r["share"]]
        if two:
            row += [r["a"], r["b"], r["delta"], r["delta_pct"], r["delta_pct_status"]]
        rows.append(row)
    unknown = ["", "", "", p["unknown"]["value"], "unknown", None]
    if two:
        ub = p["unknown_b"]["value"]
        unknown += [p["unknown"]["value"], ub, ub - p["unknown"]["value"], None, "not_applicable"]
    rows.append(unknown)  # unknown geography is its own row, never a zero territory
    return cols, rows


def region_profile(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    d = p["data"]
    cols = ["section", "id", "name", "value", "share_pct", "status"]
    rows: list[list[Any]] = [["kpi", k, "", v, None, ""] for k, v in d["kpis"].items() if v is not None]
    rows += [["top_sport", r["id"], r["name"], r["registrations"], r["share"], ""] for r in d["top_sports"]]
    rows += [["top_federation", r["id"], r["name"], r["registrations"], r["share"], ""] for r in d["top_federations"]]
    rows += [["municipality", r["code"], r["name"], r["value"], None, r["status"]] for r in (d["municipalities"] or [])]
    rows += [["history", h["label"], "", h["registrations"], None, ""] for h in d["history"]]
    return cols, rows


def _transition_row(t: dict[str, Any]) -> list[Any]:
    return [
        t["a"]["label"],
        t["b"]["label"],
        t["days_between"],
        t["gap"],
        t["n_a"],
        t["n_b"],
        t["net_change"],
        t["appeared"],
        t["disappeared"],
        t["changed"],
        t["unchanged"],
        t["moved_in"],
        t["moved_out"],
        t["unresolved_a"],
        t["unresolved_b"],
        t["balance_ok"],
        *t["changed_by_field"].values(),
    ]


TRANSITION_COLUMNS = [
    "version_a",
    "version_b",
    "days_between",
    "gap",
    "registrations_a",
    "registrations_b",
    "net_change",
    "appeared",
    "disappeared",
    "changed",
    "unchanged",
    "moved_in",
    "moved_out",
    "unresolved_a",
    "unresolved_b",
    "balance_ok",
    "changed_name",
    "changed_settlement",
    "changed_municipality",
    "changed_district",
    "changed_sport",
    "changed_legal_entity",
    "changed_benefit",
    "changed_registration_date",
]


def transitions(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return TRANSITION_COLUMNS, [_transition_row(p["data"])]


def transitions_consecutive(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return TRANSITION_COLUMNS, [_transition_row(t) for t in p["data"]]


def events(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    d = p["data"]
    cols = ["section", "period_or_id", "name", "value", "reliable_date", "coverage", "flags"]
    rows: list[list[Any]] = [
        ["series", pt["period"], "", pt["value"], None, pt["coverage"], "|".join(pt["flags"])] for pt in d["points"]
    ]
    rows += [["total", k, "", v, None, "", ""] for k, v in d["totals"].items()]
    for section in ("by_date_quality", "by_match_status", "by_reason_category", "by_sport"):
        for r in d.get(section) or []:
            rows.append([section, r["id"], r.get("name") or "", r["records"], r["reliable_date"], "", ""])
    return cols, rows


def compare(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    two = p.get("b") is not None
    metrics = ["registrations", "entities", "diversity", "reach_municipalities", "reach_districts"]
    cols = ["role", "kind", "id", "name", "metric", "value", "share_pct"]
    if two:
        cols += ["value_a", "value_b", "delta", "delta_pct", "delta_pct_status"]
    rows = []
    for r in p["data"]:
        for m in metrics:
            row = [
                r["role"],
                r["kind"],
                r["id"],
                r["name"],
                m,
                r["values"][m],
                r["values"]["share"] if m == "registrations" else None,
            ]
            if two:
                c = r["changes"][m]
                row += [c["a"], c["b"], c["delta"], c["delta_pct"], c["delta_pct_status"]]
            rows.append(row)
    return cols, rows


def _categories(p: dict[str, Any], fed: bool) -> tuple[list[str], list[list[Any]]]:
    cols = [
        "id",
        "name",
        "canonical_name",
        "registrations",
        "legal_entities",
        "share_pct",
        "districts",
        "municipalities",
        "comparability",
        "status",
    ] + (["sport_id", "sport_name"] if fed else [])
    rows = [
        [
            r["id"],
            r["name"],
            r["canonical_name"],
            r["registrations"],
            r["entities"],
            r["share"],
            r["districts"],
            r["municipalities"],
            r["comparability"],
            r["status"],
        ]
        + ([r["sport_id"], r["sport_name"]] if fed else [])
        for r in p["data"]
    ]
    return cols, rows


def sports(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _categories(p, False)


def federations(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _categories(p, True)


def _profile(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    d = p["data"]
    cols = ["section", "id", "name", "value", "share_pct", "status"]
    rows: list[list[Any]] = [["kpi", k, "", v, None, ""] for k, v in d["kpis"].items() if k != "share"]
    rows.append(["kpi", "share", "", None, d["kpis"]["share"], ""])
    rows += [["region", r["code"], r["name"], r["value"], r["share"], r["status"]] for r in d["regions"]]
    rows.append(["region", "", "", d["unknown_geography_records"], None, "unknown"])
    rows += [["history", h["label"], "", h["registrations"], None, ""] for h in d["history"]]
    rows += [["name_history", n["first"]["label"], n["label"], n["versions"], None, ""] for n in d["name_history"]]
    for f in d.get("federations") or []:
        rows.append(["federation", f["id"], f["name"], f["registrations"], f["share"], ""])
    return cols, rows


def sport_profile(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _profile(p)


def federation_profile(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    return _profile(p)


def snapshots(p: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    d = p["data"]
    cols = [
        "kind",
        "label",
        "precision",
        "sort_date",
        "source_published_at",
        "row_count",
        "duplicate_of_label",
        "published_retrospectively",
        "resource_id",
        "validation_status",
        "reason_code",
    ]
    rows = [
        [
            kind,
            s["label"],
            s["precision"],
            s["sort_date"],
            s["source_published_at"],
            s["row_count"],
            s["duplicate_of_label"],
            s["published_retrospectively"],
            s["resource_id"],
            "accepted",
            "",
        ]
        for kind in ("active", "deleted")
        for s in d[kind]
    ]
    rows += [
        [
            r["kind"],
            "",
            "",
            "",
            r["source_created_at"],
            None,
            "",
            None,
            r["resource_id"],
            r["validation_status"],
            r["reason_code"],
        ]
        for r in d["excluded_resources"]
    ]
    return cols, rows


# report -> (builder name, flattener, allowed query parameters)
REPORTS: dict[str, tuple[str, Any, tuple[str, ...]]] = {
    "overview_sports": ("overview", overview_sports, ("snapshot",)),
    "overview_districts": ("overview", overview_districts, ("snapshot",)),
    "overview_history": ("overview", overview_history, ("snapshot",)),
    "regions": ("regions", regions, ("level", "snapshot", "metric", "sport", "federation", "district", "b")),
    "region_profile": ("region_profile", region_profile, ("level", "code", "snapshot", "sport", "federation")),
    "history": (
        "history",
        history,
        ("metric", "from", "to", "dim", "series", "level", "region", "sport", "federation", "granularity"),
    ),
    "transitions": ("transitions", transitions, ("a", "b", "sport", "federation", "level", "region")),
    "transitions_consecutive": (
        "transitions_consecutive",
        transitions_consecutive,
        ("from", "to", "sport", "federation", "level", "region"),
    ),
    "events": ("events", events, ("type", "granularity", "from", "to", "sport", "federation", "level", "region")),
    "compare": (
        "compare",
        compare,
        ("kind", "ids", "metric", "snapshot", "a", "b", "sport", "federation", "level", "region", "context"),
    ),
    "sports": ("sports", sports, ("snapshot", "level", "region", "q", "sort")),
    "federations": ("federations", federations, ("snapshot", "level", "region", "q", "sort")),
    "sport_profile": ("sport_profile", sport_profile, ("id", "snapshot", "level")),
    "federation_profile": ("federation_profile", federation_profile, ("id", "snapshot", "level")),
    "snapshots": ("snapshots", snapshots, ()),
}
