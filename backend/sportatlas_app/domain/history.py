"""Time series over observed versions only: no interpolation, gaps are explicit (BR-08, FR-H03)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Connection

from ..methodology import load_methodology
from .context import Dimensions, Snapshot
from .filters import LEVEL_COLUMN, Filters
from .metrics import METRICS, rows

SERIES_COLUMN = {"sport": "sport_id", "federation": "federation_id"}


def month_of(s: Snapshot) -> str:
    return s.label[:7]


def in_range(dims: Dimensions, start: Snapshot | None, end: Snapshot | None) -> list[Snapshot]:
    lo = start.seq if start else 0
    hi = end.seq if end else dims.active[-1].seq
    return [s for s in dims.active if lo <= s.seq <= hi]


def gap_intervals(snaps: list[Snapshot]) -> list[dict[str, Any]]:
    limit = int(load_methodology()["gap_break_days"])
    out = []
    for prev, nxt in zip(snaps, snaps[1:]):
        days = (nxt.sort_date - prev.sort_date).days
        if days > limit:
            out.append(
                {
                    "from_label": prev.label,
                    "to_label": nxt.label,
                    "from_sort_date": prev.sort_date.isoformat(),
                    "to_sort_date": nxt.sort_date.isoformat(),
                    "days": days,
                }
            )
    return out


def missing_months(snaps: list[Snapshot]) -> list[str]:
    """Calendar months between the first and the last version of the range that have no version at all."""
    if not snaps:
        return []
    have = {month_of(s) for s in snaps}
    y, m = (int(x) for x in month_of(snaps[0]).split("-"))
    last = month_of(snaps[-1])
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        key = f"{y:04d}-{m:02d}"
        if key not in have:
            out.append(key)
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def initial_fill_until() -> str:
    return str(load_methodology()["initial_fill"]["until_label"])


def point_flags(s: Snapshot) -> list[str]:
    flags = []
    if s.precision == "month":
        flags.append("month_precision")
    if s.duplicate_of:
        flags.append("duplicate_snapshot")
    if month_of(s) <= initial_fill_until():
        flags.append("initial_fill_period")
    return flags


def series(
    conn: Connection,
    revision_id: str,
    dims: Dimensions,
    metric: str,
    filters: Filters,
    dim: str,
    level: str | None,
    ids: tuple[str, ...],
    snaps: list[Snapshot],
    granularity: str,
) -> dict[str, Any]:
    """One series per requested object (or one for the whole selection when ``dim`` is 'none')."""
    expr = METRICS[metric][0]
    where, params = filters.where()
    params = {"rev": revision_id, "snaps": [s.snapshot_id for s in snaps], **params}
    if dim == "none":
        key_sql, names = "'all'", {"all": ""}
        id_filter = ""
        ids = ("all",)
    else:
        column = LEVEL_COLUMN[level] if dim == "region" else SERIES_COLUMN[dim]  # type: ignore[index]
        key_sql = f"f.{column}"
        id_filter = f"AND f.{column} = ANY(:ids)"
        params["ids"] = list(ids)
        if dim == "region":
            names = {c: (dims.districts[c] if level == "district" else dims.municipalities[c][0]) for c in ids}
        elif dim == "sport":
            names = {c: dims.sports[c]["canonical_name"] for c in ids}
        else:
            names = {c: dims.federations[c]["canonical_name"] for c in ids}
    data = rows(
        conn,
        f"SELECT f.snapshot_id, {key_sql} AS series_id, {expr} AS value FROM core.registration_fact f "  # noqa: S608
        f"WHERE f.revision_id = :rev AND f.snapshot_id = ANY(:snaps) {where} {id_filter} GROUP BY 1, 2",
        params,
    )
    by = {(r["snapshot_id"], r["series_id"]): int(r["value"]) for r in data}
    points_of: dict[str, list[dict[str, Any]]] = {}
    if granularity == "year":
        years = range(snaps[0].sort_date.year, snaps[-1].sort_date.year + 1) if snaps else []
        last_of_year: dict[int, Snapshot] = {}
        for s in snaps:
            last_of_year[s.sort_date.year] = s
        latest_year = dims.latest.sort_date.year
        for sid in ids:
            pts = []
            for y in years:
                s = last_of_year.get(y)  # type: ignore[assignment]
                if s is None:  # no observation in the year: null, never 0 and never interpolated
                    pts.append(
                        {
                            "period": str(y),
                            "label": None,
                            "precision": None,
                            "sort_date": None,
                            "value": None,
                            "status": "no_observation",
                            "flags": [],
                        }
                    )
                    continue
                flags = point_flags(s) + (["incomplete_current_year"] if y == latest_year and not _is_year_end(s) else [])
                pts.append(
                    {
                        "period": str(y),
                        **s.public(),
                        "value": by.get((s.snapshot_id, sid), 0),
                        "status": "observed",
                        "flags": flags + (["not_year_end"] if not _is_year_end(s) else []),
                    }
                )
            points_of[sid] = pts
    else:
        for sid in ids:
            points_of[sid] = [
                {
                    "period": s.label,
                    **s.public(),
                    "value": by.get((s.snapshot_id, sid), 0),
                    "status": "observed",
                    "flags": point_flags(s),
                }
                for s in snaps
            ]
    return {
        "series": [{"id": sid, "name": names[sid], "points": points_of[sid]} for sid in ids],
        "gap_intervals": gap_intervals(snaps),
        "missing_months": missing_months(snaps),
        "initial_fill": {
            "until_label": initial_fill_until(),
            "interpretation": True,
            "applies": any(month_of(s) <= initial_fill_until() for s in snaps),
        },
    }


def _is_year_end(s: Snapshot) -> bool:
    end = s.period_end if isinstance(s.period_end, date) else s.sort_date
    return end.month == 12 and (s.precision == "month" or end.day == 31)
