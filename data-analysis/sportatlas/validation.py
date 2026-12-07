"""Validation of downloaded payloads before they are accepted into the raw store."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from .titles import ACTIVE, DELETED

KEY_COLUMN = "Регистрационен № на СК"
REQUIRED_COLUMNS = {
    ACTIVE: ["Регистрационен № на СК", "Наименование на СК", "Седалище", "ЕИК", "Спорт/сходни спортове"],
    DELETED: ["Регистрационен № на СК", "Дата заличаване", "Наименование на СК"],
}


@dataclass
class PayloadCheck:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    n_rows: int | None = None
    n_cols: int | None = None
    header: list[str] | None = None
    encoding: str | None = None
    has_bom: bool = False
    extra_bom_in_header: bool = False


def clean_header_cell(value: str) -> str:
    """Header cells may carry a second BOM (observed in 2019-2022 files) and stray whitespace."""
    return value.replace("\ufeff", "").strip()


def decode_bytes(data: bytes) -> tuple[str, str, bool]:
    """Decode bytes; returns (text, encoding, has_bom). Raises UnicodeDecodeError if undecodable."""
    has_bom = data.startswith(b"\xef\xbb\xbf")
    try:
        return data.decode("utf-8-sig"), "utf-8", has_bom
    except UnicodeDecodeError:
        return data.decode("cp1251"), "cp1251", False


def looks_like_html(data: bytes) -> bool:
    head = data[:2000].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html") or b"<html" in head or b"<body" in head


def read_csv_rows(data: bytes) -> tuple[list[str], list[list[str]], str, bool]:
    text, enc, bom = decode_bytes(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=",", quotechar='"', strict=True)
    rows = list(reader)
    if not rows:
        return [], [], enc, bom
    return rows[0], rows[1:], enc, bom


def validate_csv_payload(
    data: bytes,
    resource_type: str,
    http_status: int = 200,
    content_type: str = "",
    previous_rows: int | None = None,
    max_row_drop_ratio: float = 0.5,
) -> PayloadCheck:
    """Structural validation. A payload failing validation must never replace a valid version."""
    chk = PayloadCheck(ok=False)
    if http_status != 200:
        chk.errors.append(f"http_status_{http_status}")
        return chk
    if not data:
        chk.errors.append("empty_body")
        return chk
    if looks_like_html(data) or "text/html" in (content_type or "").lower():
        chk.errors.append("html_instead_of_csv")
        return chk
    try:
        header, rows, enc, bom = read_csv_rows(data)
    except (UnicodeDecodeError, csv.Error) as exc:
        chk.errors.append(f"unparseable_csv:{type(exc).__name__}")
        return chk
    chk.extra_bom_in_header = any("\ufeff" in h for h in header)
    chk.header, chk.encoding, chk.has_bom = [clean_header_cell(h) for h in header], enc, bom
    chk.n_cols, chk.n_rows = len(header), len(rows)
    if not header:
        chk.errors.append("missing_header")
        return chk
    missing = [c for c in REQUIRED_COLUMNS.get(resource_type, [KEY_COLUMN]) if c not in chk.header]
    if missing:
        chk.errors.append("missing_required_columns:" + "|".join(missing))
        other = DELETED if resource_type == ACTIVE else ACTIVE
        if all(c in chk.header for c in REQUIRED_COLUMNS[other]):
            chk.errors.append(f"content_matches_other_type:{other}")
    bad_width = sum(1 for r in rows if len(r) != len(header))
    if bad_width:
        chk.errors.append(f"rows_with_wrong_field_count:{bad_width}")
    if len(rows) == 0:
        chk.errors.append("no_data_rows")
    if previous_rows and len(rows) < previous_rows * (1 - max_row_drop_ratio):
        chk.errors.append(f"row_count_drop_gt_{int(max_row_drop_ratio * 100)}pct:{previous_rows}->{len(rows)}")
    chk.ok = not chk.errors
    return chk
