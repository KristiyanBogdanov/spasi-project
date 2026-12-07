"""Explicit registry events: registrations by their stated date and deletion records (BR-09, BR-10).

Never a deletion rate, never "closed clubs", never "newly created organisations" (BR-14).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import Connection

from ..api.errors import invalid
from .context import Dimensions
from .filters import LEVEL_COLUMN, Filters
from .history import initial_fill_until
from .metrics import rows

PERIOD_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")
GRANULARITY = {"month": ("YYYY-MM", 7), "year": ("YYYY", 4)}


def check_period(value: str | None, param: str) -> str | None:
    if value is None or value == "":
        return None
    if not PERIOD_RE.match(value[:7]):
        raise invalid(param, "Expected a period as YYYY or YYYY-MM.")
    return value[:7]


def _periods(first: str, last: str, granularity: str) -> list[str]:
    if granularity == "year":
        return [str(y) for y in range(int(first[:4]), int(last[:4]) + 1)]
    y, m = int(first[:4]), int(first[5:7] or 1)
    end = last[:7] if len(last) >= 7 else last[:4] + "-12"
    out = []
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _bounds(p_from: str | None, p_to: str | None, granularity: str) -> tuple[str | None, str | None]:
    lo = None if p_from is None else (p_from[:4] + "-01-01" if len(p_from) == 4 else p_from + "-01")
    hi = None
    if p_to is not None:
        hi = p_to[:4] + "-12-31" if len(p_to) == 4 else p_to + "-31"
    return lo, hi


def registrations(
    conn: Connection, revision_id: str, dims: Dimensions, granularity: str, filters: Filters, p_from: str | None, p_to: str | None
) -> dict[str, Any]:
    """One row per registration number, counted by the period of its registration date."""
    fmt, width = GRANULARITY[granularity]
    parts: list[str] = []
    params: dict[str, Any] = {"rev": revision_id}
    if filters.sports:
        parts.append("AND e.sport_id = ANY(:sports)")
        params["sports"] = list(filters.sports)
    if filters.federations:
        parts.append("AND e.federation_id = ANY(:federations)")
        params["federations"] = list(filters.federations)
    if filters.region and filters.level:
        parts.append(f"AND e.{LEVEL_COLUMN[filters.level]} = :region")
        params["region"] = filters.region
    where = " ".join(parts)
    latest_id = dims.latest.snapshot_id
    data = rows(
        conn,
        f"SELECT to_char(e.registration_date, '{fmt}') AS period, count(*) AS n, "  # noqa: S608
        f"count(*) FILTER (WHERE e.last_snapshot_id = :latest) AS in_latest "
        f"FROM core.registration_event e WHERE e.revision_id = :rev {where} GROUP BY 1",
        {**params, "latest": latest_id},
    )
    by = {r["period"]: r for r in data if r["period"] is not None}
    undated = next((int(r["n"]) for r in data if r["period"] is None), 0)
    snapshot_months = {s.label[:7] for s in dims.active}
    first_month, last_month = dims.active[0].label[:7], dims.latest.label[:7]
    observed = sorted(by)
    start = p_from or (min(observed + [first_month])[:width] if observed else first_month[:width])
    end = p_to or last_month[:width]
    fill_until = initial_fill_until()
    latest = dims.latest
    points = []
    for period in _periods(start, end, granularity):
        months = [period] if granularity == "month" else [f"{period}-{m:02d}" for m in range(1, 13)]
        with_version = [m for m in months if m in snapshot_months]
        if months[-1] < first_month:
            coverage = "before_first_snapshot"
        elif len(with_version) == len([m for m in months if first_month <= m <= last_month]) and with_version:
            coverage = "covered_by_snapshots"
        else:
            coverage = "partially_observed"
        flags = []
        if months[0] <= fill_until:
            flags.append("initial_fill_period")
        if period[:4] == latest.label[:4] and not (latest.label[5:7] == "12"):
            flags.append("incomplete_current_year")
        r = by.get(period)
        points.append(
            {
                "period": period,
                "value": int(r["n"]) if r else 0,
                "of_which_in_latest_snapshot": int(r["in_latest"]) if r else 0,
                "coverage": coverage,
                "flags": flags,
            }
        )
    return {
        "points": points,
        "totals": {
            "registration_numbers": sum(int(r["n"]) for r in data),
            "undated": undated,
            "in_range": sum(p["value"] for p in points),
        },
        "first_snapshot_label": dims.active[0].label,
        "latest_snapshot_label": latest.label,
        "initial_fill": {"until_label": fill_until, "interpretation": True},
    }


def deletions(
    conn: Connection, revision_id: str, dims: Dimensions, granularity: str, filters: Filters, p_from: str | None, p_to: str | None
) -> dict[str, Any]:
    """Unique deletion records. Only reliably dated ones enter the time series; none is lost from the totals."""
    fmt, width = GRANULARITY[granularity]
    parts: list[str] = []
    params: dict[str, Any] = {"rev": revision_id}
    if filters.sports:
        parts.append("AND d.sport_id = ANY(:sports)")
        params["sports"] = list(filters.sports)
    if filters.federations:
        parts.append("AND d.federation_id = ANY(:federations)")
        params["federations"] = list(filters.federations)
    where = " ".join(parts)
    base = f"FROM core.deletion_event d WHERE d.revision_id = :rev {where}"  # noqa: S608
    series = rows(
        conn,
        f"SELECT to_char(d.deletion_date, '{fmt}') AS period, count(*) AS n {base} AND d.date_quality = 'ok' GROUP BY 1",
        params,
    )  # noqa: S608
    by = {r["period"]: int(r["n"]) for r in series if r["period"] is not None}
    totals = rows(
        conn,
        f"SELECT count(*) AS all_unique, count(*) FILTER (WHERE d.in_latest_list) AS in_latest_list, "  # noqa: S608
        f"count(*) FILTER (WHERE d.date_quality = 'ok') AS reliable_date, "
        f"count(*) FILTER (WHERE d.date_quality <> 'ok') AS unreliable_date, "
        f"count(*) FILTER (WHERE d.placeholder_regno) AS placeholder_number {base}",
        params,
    )[0]

    def breakdown(column: str) -> list[dict[str, Any]]:
        return [
            {"id": r["id"], "records": int(r["n"]), "reliable_date": int(r["ok"])}
            for r in rows(
                conn,
                f"SELECT d.{column} AS id, count(*) AS n, count(*) FILTER (WHERE d.date_quality = 'ok') AS ok {base} "  # noqa: S608
                f"GROUP BY 1 ORDER BY 2 DESC, 1",
                params,
            )
        ]

    by_sport = breakdown("sport_id")
    for r in by_sport:
        r["name"] = dims.sports.get(r["id"], {}).get("canonical_name", r["id"])
    lists = dims.deleted
    first_list = lists[0].label if lists else None
    observed = sorted(by)
    start = p_from or (observed[0][:width] if observed else (first_list or dims.latest.label)[:width])
    end = p_to or ((lists[-1].label if lists else dims.latest.label)[:width])
    latest_list = lists[-1] if lists else None
    points = []
    for period in _periods(start, end, granularity):
        retro = first_list is not None and (period if granularity == "month" else period + "-12") < first_list[:7]
        flags = ["listed_retrospectively"] if retro else []
        if latest_list and period[:4] == latest_list.label[:4] and latest_list.label[5:7] != "12":
            flags.append("incomplete_current_year")
        points.append(
            {
                "period": period,
                "value": by.get(period, 0),
                "coverage": "listed_retrospectively" if retro else "within_deleted_list_series",
                "flags": flags,
            }
        )
    return {
        "points": points,
        "totals": {k: int(v) for k, v in totals.items()},
        "by_date_quality": breakdown("date_quality"),
        "by_match_status": breakdown("match_status"),
        "by_reason_category": breakdown("reason_category"),
        "by_sport": by_sport,
        "lists": {"count": len(lists), "first_label": first_list, "latest_label": latest_list.label if latest_list else None},
    }
