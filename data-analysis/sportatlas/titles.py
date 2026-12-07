"""Classification of portal resources and extraction of the 'as of' date from titles."""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

ACTIVE = "active_snapshot"
DELETED = "deleted_snapshot"
OTHER = "other"
UNKNOWN = "unknown"

_RE_DAY = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)")
_RE_MONTH = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{4})(?!\d)")


@dataclass(frozen=True)
class TitleInfo:
    resource_type: str
    snapshot_label: str | None  # 'YYYY-MM-DD' or 'YYYY-MM'
    precision: str | None  # 'day' | 'month'
    sort_date: date | None  # ordering key; month precision -> last day of month (convention)
    has_as_of_marker: bool  # title contains the word 'към'
    issues: tuple[str, ...]


def classify_title(title: str) -> str:
    t = (title or "").strip().lower()
    if not t:
        return UNKNOWN
    if t.startswith("заличени спортни клубове"):
        return DELETED
    if t.startswith("регистър на спортните клубове"):
        return ACTIVE
    if "клуб" in t or "регистър" in t:
        return UNKNOWN  # looks related but does not match a known series -> manual review
    return OTHER


def parse_title(title: str) -> TitleInfo:
    rtype = classify_title(title)
    issues: list[str] = []
    t = title or ""
    has_marker = "към" in t.lower()
    day_matches = _RE_DAY.findall(t)
    label = precision = None
    sort_date = None
    if len(day_matches) == 1:
        d, m, y = (int(x) for x in day_matches[0])
        try:
            sort_date = date(y, m, d)
            label, precision = sort_date.isoformat(), "day"
        except ValueError:
            issues.append("invalid_day_date_in_title")
    elif len(day_matches) > 1:
        issues.append("multiple_dates_in_title")
    else:
        month_matches = _RE_MONTH.findall(t)
        if len(month_matches) == 1:
            m, y = (int(x) for x in month_matches[0])
            if 1 <= m <= 12:
                last = calendar.monthrange(y, m)[1]
                sort_date = date(y, m, last)
                label, precision = f"{y:04d}-{m:02d}", "month"
            else:
                issues.append("invalid_month_in_title")
        elif len(month_matches) > 1:
            issues.append("multiple_dates_in_title")
        else:
            issues.append("no_date_in_title")
    return TitleInfo(rtype, label, precision, sort_date, has_marker, tuple(issues))
