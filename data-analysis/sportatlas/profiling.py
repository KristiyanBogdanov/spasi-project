"""Column/file profiling helpers (no values of sensitive columns ever leave these functions)."""
from __future__ import annotations

import calendar
import re
from collections import Counter
from datetime import date

import pandas as pd

from .normalize import eik_check, parse_registry_date, split_registration_no
from .parsing import clean_text

# Sensitivity classification used by profiling, exports and the privacy scan.
SENSITIVE_COLUMNS = {  # may contain personal data of natural persons -> never exported / printed
    "address": "contact/location of the seat; may be a private home address",
    "phone": "contact data, frequently personal mobile numbers",
    "email": "contact data, frequently personal mailboxes",
    "representation": "names of natural persons representing the club",
}
RESTRICTED_COLUMNS = {  # entity-level identifiers/names; internal use, not in aggregated public tables
    "eik": "legal entity identifier (internal matching only; 10-digit values may be personal IDs)",
    "club_name": "name of the legal entity; can embed a person's name",
    "certificate_no": "administrative document number",
    "deletion_reason": "free text; may reference persons or case numbers",
    "registration_no": "entity-level registry number",
    "osk_membership": "free text / reference to another entity",
}
PLACEHOLDERS = {"-", "--", "—", "няма", "не", "n/a", "na", "0", ".", "x", "х", "няма данни"}


def value_shape(value: str) -> str:
    """Replace digits with 9 and letters with a: reveals layouts without revealing content."""
    return re.sub(r"[^\W\d_]", "a", re.sub(r"\d", "9", value))


def period_bounds(label: str, precision: str) -> tuple[date, date]:
    if precision == "day":
        d = date.fromisoformat(label)
        return d, d
    y, m = (int(x) for x in label.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def profile_column(raw: pd.Series, name: str) -> dict:
    """Profile one column of raw strings (as read from the file)."""
    if raw.isna().all():
        return {"column": name, "in_schema": False}
    s = raw.fillna("")
    trimmed = s.map(clean_text)
    nonempty = trimmed[trimmed != ""]
    out = {
        "column": name,
        "in_schema": True,
        "n_rows": int(len(s)),
        "n_empty": int((s == "").sum()),
        "n_whitespace_only": int(((s != "") & (trimmed == "")).sum()),
        "n_placeholder": int(trimmed.str.lower().isin(PLACEHOLDERS).sum()),
        "n_changed_by_trim": int((s != trimmed).sum()),
        "n_multiline": int(s.str.contains(r"[\r\n]", regex=True).sum()),
        "n_nbsp": int(s.str.contains(" ", regex=False).sum()),
        "distinct_raw_nonempty": int(s[s != ""].nunique()),
        "distinct_trimmed_nonempty": int(nonempty.nunique()),
        "distinct_casefold_nonempty": int(nonempty.str.lower().nunique()),
        "n_duplicated_values": int(nonempty.duplicated(keep=False).sum()),
        "min_len": int(nonempty.str.len().min()) if len(nonempty) else 0,
        "max_len": int(nonempty.str.len().max()) if len(nonempty) else 0,
    }
    shapes = Counter(nonempty.map(value_shape))
    out["n_shapes"] = len(shapes)
    if name not in SENSITIVE_COLUMNS and name not in ("club_name", "deletion_reason"):
        out["top_shapes"] = "; ".join(f"{k} x{v}" for k, v in shapes.most_common(3))
    else:
        out["top_shapes"] = "(suppressed: sensitive)"
    return out


def typed_checks(df: pd.DataFrame, kind: str, label: str, precision: str) -> tuple[dict, pd.DataFrame]:
    """Type/validity checks. Returns (counters, per-row flags frame for the private quarantine)."""
    start, end = period_bounds(label, precision)
    flags = []
    counters: dict[str, int] = {}

    def add(mask: pd.Series, reason: str) -> None:
        counters[reason] = int(mask.sum())
        if mask.any():
            flags.append(pd.DataFrame({"snapshot_row_id": df.loc[mask, "snapshot_row_id"], "reason": reason}))

    regno = df["registration_no"].fillna("").map(clean_text)
    parts = regno.map(split_registration_no)
    add(parts.map(lambda p: p[0] is None), "registration_no_malformed")
    add(regno.duplicated(keep=False) & (regno != ""), "registration_no_duplicated_in_file")
    date_col = "registration_date" if kind == "active" else "deletion_date"
    parsed = df[date_col].fillna("").map(parse_registry_date)
    iso = parsed.map(lambda p: p[0])
    fmt = parsed.map(lambda p: p[1])
    counters["date_formats"] = dict(Counter(fmt))
    add(iso.isna() & (fmt != "empty"), f"{date_col}_unparsed")
    add(fmt == "empty", f"{date_col}_empty")
    add(iso.notna() & (iso > end.isoformat()), f"{date_col}_after_snapshot_period")
    add(iso.notna() & (iso < "2019-01-18"), f"{date_col}_before_register_in_force")
    if kind == "active":
        status = df["eik"].fillna("").map(eik_check)
        counters["eik_status"] = dict(Counter(status))
        for st in ("empty", "short", "len10", "bad_checksum", "non_numeric", "bad_length"):
            add(status == st, f"eik_{st}")
        eik = df["eik"].fillna("").map(clean_text)
        add(eik.duplicated(keep=False) & (eik != ""), "eik_repeated_in_file")
    full_dup = df.drop(columns=["snapshot_id", "snapshot_row_id", "row_no"]).duplicated(keep=False)
    add(full_dup, "fully_duplicated_row")
    counters["date_min"] = iso.dropna().min() if iso.notna().any() else None
    counters["date_max"] = iso.dropna().max() if iso.notna().any() else None
    flag_df = pd.concat(flags, ignore_index=True) if flags else pd.DataFrame(columns=["snapshot_row_id", "reason"])
    return counters, flag_df
