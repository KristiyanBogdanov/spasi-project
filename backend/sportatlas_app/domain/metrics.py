"""Indicators (BR-01..BR-07). The SQL expressions live in one fixed dictionary; nothing is built from input."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from ..api.errors import invalid
from .filters import Filters

UNKNOWN_SPORT = "s000"
UNKNOWN_FEDERATION = "000"

# metric id -> (SQL aggregate over alias f, unit)
METRICS: dict[str, tuple[str, str]] = {
    "registrations": ("count(*)", "registrations"),
    "entities": ("count(DISTINCT f.entity_key)", "legal_entities"),
    "diversity": (f"count(DISTINCT f.sport_id) FILTER (WHERE f.sport_id <> '{UNKNOWN_SPORT}')", "sport_categories"),
    "reach_municipalities": ("count(DISTINCT f.municipality_code)", "municipalities"),
    "reach_districts": ("count(DISTINCT f.district_code)", "districts"),
}
ATLAS_METRICS = ("registrations", "entities", "diversity")

KPI_SQL = f"""
    count(*) AS registrations,
    count(DISTINCT f.entity_key) AS entities,
    count(*) FILTER (WHERE f.entity_key IS NULL) AS entities_unknown,
    count(DISTINCT f.sport_id) FILTER (WHERE f.sport_id <> '{UNKNOWN_SPORT}') AS diversity,
    count(DISTINCT f.federation_id) FILTER (WHERE f.federation_id <> '{UNKNOWN_FEDERATION}') AS federations,
    count(DISTINCT f.municipality_code) AS reach_municipalities,
    count(DISTINCT f.district_code) AS reach_districts,
    count(*) FILTER (WHERE f.municipality_code IS NULL) AS unknown_municipality_records,
    count(*) FILTER (WHERE f.district_code IS NULL) AS unknown_district_records,
    count(*) FILTER (WHERE f.reg_key IS NULL) AS unresolved_records
"""
KPI_KEYS = [
    "registrations",
    "entities",
    "entities_unknown",
    "diversity",
    "federations",
    "reach_municipalities",
    "reach_districts",
    "unknown_municipality_records",
    "unknown_district_records",
    "unresolved_records",
]


def check_metric(metric: str | None, allowed: tuple[str, ...] | None = None, default: str = "registrations") -> str:
    """Unknown indicators (including anything per head of anything) are invalid parameters."""
    if metric is None or metric == "":
        return default
    names = allowed or tuple(METRICS)
    if metric not in names:
        raise invalid("metric", "Unknown or unsupported indicator.", allowed=list(names))
    return metric


def rows(conn: Connection, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def kpis(conn: Connection, revision_id: str, snapshot_id: str, filters: Filters) -> dict[str, int]:
    """All indicators of one selection in one pass. Totals are always computed on the union itself."""
    where, params = filters.where()
    row = (
        conn.execute(
            text(f"SELECT {KPI_SQL} FROM core.registration_fact f WHERE f.revision_id = :rev AND f.snapshot_id = :snap {where}"),  # noqa: S608
            {"rev": revision_id, "snap": snapshot_id, **params},
        )
        .mappings()
        .one()
    )
    return {k: int(row[k]) for k in KPI_KEYS}


def share(numerator: int | None, denominator: int | None) -> float | None:
    """BR-05: percent of the stated denominator; a zero denominator is 'not applicable', never 0 or 100."""
    if numerator is None or not denominator:
        return None
    return 100.0 * numerator / denominator


def delta(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else b - a


def delta_pct(a: int | None, b: int | None) -> float | None:
    """BR-07: defined only for A > 0; 0 -> N has an absolute difference but no relative change."""
    if a is None or b is None or a <= 0:
        return None
    return 100.0 * (b - a) / a


def change(a: int | None, b: int | None) -> dict[str, Any]:
    pct = delta_pct(a, b)
    return {
        "a": a,
        "b": b,
        "delta": delta(a, b),
        "delta_pct": pct,
        "delta_pct_status": "ok" if pct is not None else ("unknown" if a is None or b is None else "not_applicable"),
    }
