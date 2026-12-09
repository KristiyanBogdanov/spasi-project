"""CSV for downloads (spec §9.3): UTF-8 with BOM, comma, CRLF, Bulgarian header, no comment lines."""
from __future__ import annotations

import csv
import io


def csv_bytes(header: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow(["" if x is None else x for x in r])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")
