"""Territories: every unit of the reference is present; zero, unknown and absence stay distinct (BR-04)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection

from .context import Dimensions, Snapshot
from .filters import LEVEL_COLUMN, Filters
from .metrics import KPI_SQL, METRICS, change, kpis, rows, share


def _values(
    conn: Connection, revision_id: str, snapshot_id: str, level: str, metric: str, filters: Filters, district: str | None
) -> tuple[dict[str, int], dict[str, int], int, int, int]:
    """(value by code, registrations by code, unknown records, value over the unknown rows, total registrations)."""
    col = LEVEL_COLUMN[level]
    expr = METRICS[metric][0]
    where, params = filters.where()
    params = {"rev": revision_id, "snap": snapshot_id, **params}
    scope = ""
    if district:
        scope = "AND f.district_code = :district"
        params["district"] = district
    data = rows(
        conn,
        f"SELECT f.{col} AS code, {expr} AS value, count(*) AS registrations FROM core.registration_fact f "  # noqa: S608
        f"WHERE f.revision_id = :rev AND f.snapshot_id = :snap {where} {scope} GROUP BY f.{col}",
        params,
    )
    values = {r["code"]: int(r["value"]) for r in data if r["code"] is not None}
    regs = {r["code"]: int(r["registrations"]) for r in data if r["code"] is not None}
    unknown = next((r for r in data if r["code"] is None), None)
    total = sum(int(r["registrations"]) for r in data)
    return values, regs, int(unknown["registrations"]) if unknown else 0, int(unknown["value"]) if unknown else 0, total


def regions_table(
    conn: Connection,
    revision_id: str,
    dims: Dimensions,
    snap: Snapshot,
    level: str,
    metric: str,
    filters: Filters,
    district: str | None = None,
    b: Snapshot | None = None,
) -> dict[str, Any]:
    values, regs, unknown_n, unknown_value, total_regs = _values(
        conn, revision_id, snap.snapshot_id, level, metric, filters, district
    )
    scoped = Filters(filters.sports, filters.federations, "district" if district else None, district)
    total = kpis(conn, revision_id, snap.snapshot_id, scoped)
    b_values: dict[str, int] = {}
    b_unknown_n = b_unknown_value = 0
    b_total = None
    if b is not None:
        b_values, _b_regs, b_unknown_n, b_unknown_value, _ = _values(
            conn, revision_id, b.snapshot_id, level, metric, filters, district
        )
        b_total = kpis(conn, revision_id, b.snapshot_id, scoped)
    units: list[tuple[str, str, str | None]]
    if level == "district":
        units = [(code, name, None) for code, name in dims.districts.items()]
    else:
        units = [
            (code, name, parent) for code, (name, parent) in dims.municipalities.items() if not district or parent == district
        ]
    data = []
    for code, name, parent in units:
        value = values.get(code, 0)
        row: dict[str, Any] = {
            "code": code,
            "name": name,
            "parent_code": parent,
            "value": value,
            # a zero is "no registration" only when nothing in the selection has unknown geography
            "status": "observed" if value > 0 else ("zero" if unknown_n == 0 else "zero_with_unknown"),
            "share": share(regs.get(code, 0), total_regs) if metric == "registrations" else None,
        }
        if b is not None:
            bv = b_values.get(code, 0)
            row.update(change(value, bv))
            row["status_b"] = "observed" if bv > 0 else ("zero" if b_unknown_n == 0 else "zero_with_unknown")
        data.append(row)
    key = (lambda r: (-(r["delta"] or 0), r["code"])) if b is not None else (lambda r: (-r["value"], r["code"]))
    data.sort(key=key)
    out: dict[str, Any] = {
        "data": data,
        "unknown_geography_records": unknown_n,
        "unknown": {"records": unknown_n, "value": unknown_value, "status": "unknown"},
        "totals": {
            "value": total[metric],
            "registrations": total["registrations"],
            "units": len(units),
            "units_with_value": sum(1 for r in data if r["value"] > 0),
        },
    }
    if b is not None and b_total is not None:
        out["unknown_b"] = {"records": b_unknown_n, "value": b_unknown_value, "status": "unknown"}
        out["totals"].update({k: v for k, v in change(total[metric], b_total[metric]).items()})
        out["totals"]["units_with_value_b"] = sum(1 for r in data if (r.get("b") or 0) > 0)
    return out


def top_groups(
    conn: Connection, revision_id: str, snapshot_id: str, group: str, filters: Filters, limit: int | None, labels: dict[str, str]
) -> list[dict[str, Any]]:
    """Ranking by registrations for a fixed grouping column, with the share of the whole selection."""
    column = {
        "sport": "sport_id",
        "federation": "federation_id",
        "district": "district_code",
        "municipality": "municipality_code",
    }[group]
    where, params = filters.where()
    data = rows(
        conn,
        f"SELECT f.{column} AS id, count(*) AS registrations, count(DISTINCT f.entity_key) AS entities "  # noqa: S608
        f"FROM core.registration_fact f WHERE f.revision_id = :rev AND f.snapshot_id = :snap {where} "
        f"AND f.{column} IS NOT NULL GROUP BY f.{column} ORDER BY 2 DESC, 1",
        {"rev": revision_id, "snap": snapshot_id, **params},
    )
    denominator = kpis(conn, revision_id, snapshot_id, filters)["registrations"]
    out = [
        {
            "id": r["id"],
            "name": labels.get(r["id"], r["id"]),
            "registrations": int(r["registrations"]),
            "entities": int(r["entities"]),
            "share": share(int(r["registrations"]), denominator),
        }
        for r in data
    ]
    return out[:limit] if limit else out


def snapshot_labels(conn: Connection, revision_id: str, snapshot_id: str, kind: str) -> dict[str, str]:
    """Names as written in the given version (the label of the date, not the canonical one)."""
    table, key = (
        ("core.sport_snapshot_label", "sport_id") if kind == "sport" else ("core.federation_snapshot_label", "federation_id")
    )
    return {
        r["id"]: r["label"]
        for r in rows(
            conn,
            f"SELECT {key} AS id, label FROM {table} WHERE revision_id = :rev AND snapshot_id = :snap",  # noqa: S608
            {"rev": revision_id, "snap": snapshot_id},
        )
    }


def region_series(conn: Connection, revision_id: str, dims: Dimensions, filters: Filters) -> list[dict[str, Any]]:
    """Registrations of a selection in every version (short history for profiles and panels)."""
    where, params = filters.where()
    data = {
        r["snapshot_id"]: r
        for r in rows(
            conn,
            f"SELECT f.snapshot_id, {KPI_SQL} FROM core.registration_fact f WHERE f.revision_id = :rev {where} GROUP BY f.snapshot_id",  # noqa: S608
            {"rev": revision_id, **params},
        )
    }
    out = []
    for s in dims.active:
        r = data.get(s.snapshot_id)
        out.append(
            {
                **s.public(),
                "registrations": int(r["registrations"]) if r else 0,
                "entities": int(r["entities"]) if r else 0,
                "diversity": int(r["diversity"]) if r else 0,
                "reach_municipalities": int(r["reach_municipalities"]) if r else 0,
                "reach_districts": int(r["reach_districts"]) if r else 0,
            }
        )
    return out
