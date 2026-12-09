"""Shared formulas (spec §8). The frontend mirrors only what it needs for display (lib/versions.ts)."""
from __future__ import annotations

from datetime import date


def version_display(label: str) -> str:
    """'2026-09-25' -> '25.09.2026'; '2022-04' -> '04.2022'."""
    if len(label) == 7:
        return f"{label[5:7]}.{label[0:4]}"
    return f"{label[8:10]}.{label[5:7]}.{label[0:4]}"


def year_earlier(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def default_base_index(as_ofs: list[date], i: int) -> int:
    """Latest version whose as_of is at least 12 months before version i; else the first version.

    For the first version the base is the version itself (all changes are 0).
    """
    limit = year_earlier(as_ofs[i])
    best = -1
    for k in range(i):
        if as_ofs[k] <= limit:
            best = k
    return best if best >= 0 else 0


def change(v: int, b: int) -> int:
    return v - b


def change_pct(v: int, b: int) -> float | None:
    """(v - b) / b, only when b >= 10 (spec §8.2)."""
    if b < 10:
        return None
    return (v - b) / b


def rank(value: int, values: list[int]) -> int:
    """1 + number of units with more clubs (ties share a place)."""
    return 1 + sum(1 for x in values if x > value)


def flows(prev: set[str] | None, cur: set[str]) -> tuple[int, int]:
    """(added, removed) between consecutive main versions over valid registration numbers."""
    if prev is None:
        return len(cur), 0
    return len(cur - prev), len(prev - cur)


def months_between(a: date, b: date) -> float:
    return (b.year - a.year) * 12 + (b.month - a.month) + (b.day - a.day) / 31.0


def axis_breaks(as_ofs: list[date], max_gap_months: float = 6.0) -> list[tuple[int, int]]:
    """Pairs of consecutive version indexes more than 6 months apart (spec §8.1)."""
    return [(k - 1, k) for k in range(1, len(as_ofs)) if months_between(as_ofs[k - 1], as_ofs[k]) > max_gap_months]
