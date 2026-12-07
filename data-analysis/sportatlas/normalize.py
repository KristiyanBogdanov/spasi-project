"""Value-level normalisation: dates, identifiers, categorical fields."""
from __future__ import annotations

import re
from datetime import date

from .parsing import clean_text

_RE_DMY_DOT = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
_RE_YMD_SLASH = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$")
_RE_DMY_DASH2 = re.compile(r"^(\d{2})-(\d{2})-(\d{2})$")


def parse_registry_date(value: str) -> tuple[str | None, str]:
    """Parse the three date layouts observed in the registry exports.

    Returns (ISO date or None, format tag). Layouts:
      'DD.MM.YYYY' (2019-2022 files), 'YYYY/MM/DD' (02.2025 onwards) and 'DD-MM-YY' (01.2025 only;
      day-first order verified against the same records in the 02.2025 file).
    """
    v = clean_text(value or "")
    if v == "":
        return None, "empty"
    for rx, tag, order in (
        (_RE_DMY_DOT, "DD.MM.YYYY", "dmy"),
        (_RE_YMD_SLASH, "YYYY/MM/DD", "ymd"),
        (_RE_DMY_DASH2, "DD-MM-YY", "dmy2"),
    ):
        m = rx.match(v)
        if not m:
            continue
        a, b, c = (int(x) for x in m.groups())
        try:
            if order == "dmy":
                d = date(c, b, a)
            elif order == "ymd":
                d = date(a, b, c)
            else:
                d = date(2000 + c, b, a)
        except ValueError:
            return None, "invalid:" + tag
        return d.isoformat(), tag
    return None, "unparsed"


def eik_check(value: str) -> str:
    """Classify an EIK/BULSTAT value.

    Algorithm (documented, public: BULSTAT register check digit for 9-digit codes): weights 1..8 over
    the first eight digits, mod 11; if the remainder is 10, weights 3..10, mod 11; a remainder of 10
    then maps to 0. The result must equal the ninth digit. 13-digit codes (branches) validate the
    first nine digits the same way and digits 9-12 with weights (2,7,3,5) / (4,9,5,7).
    Returns one of: valid9, valid13, bad_checksum, len10 (cannot be an EIK; possibly a personal
    identifier - never exported), short (fewer than 9 digits), non_numeric, empty.
    """
    v = clean_text(value or "")
    if v == "":
        return "empty"
    if not v.isdigit():
        return "non_numeric"
    if len(v) == 9:
        return "valid9" if _eik9_ok(v) else "bad_checksum"
    if len(v) == 13:
        return "valid13" if _eik9_ok(v[:9]) and _eik13_ok(v) else "bad_checksum"
    if len(v) == 10:
        return "len10"
    if len(v) < 9:
        return "short"
    return "bad_length"


def _eik9_ok(v: str) -> bool:
    digits = [int(c) for c in v]
    r = sum(d * w for d, w in zip(digits[:8], range(1, 9))) % 11
    if r == 10:
        r = sum(d * w for d, w in zip(digits[:8], range(3, 11))) % 11
        if r == 10:
            r = 0
    return r == digits[8]


def _eik13_ok(v: str) -> bool:
    digits = [int(c) for c in v]
    r = sum(d * w for d, w in zip(digits[8:12], (2, 7, 3, 5))) % 11
    if r == 10:
        r = sum(d * w for d, w in zip(digits[8:12], (4, 9, 5, 7))) % 11
        if r == 10:
            r = 0
    return r == digits[12]


_RE_REGNO = re.compile(r"^(\d{3})-(\d{3})$")


def split_registration_no(value: str) -> tuple[str | None, str | None]:
    """Return (prefix, sequence) for well-formed 'NNN-NNN' numbers, otherwise (None, None)."""
    m = _RE_REGNO.match(clean_text(value or ""))
    return (m.group(1), m.group(2)) if m else (None, None)


BENEFIT_RULES = {
    # normalised value -> list of observed raw spellings (lower-cased, trimmed)
    "обществена": ["обществена", "общестевна", "общестена", "общестевена", "обществен", "обществна", "общесвена"],
    "частна": ["частна", "частно"],
    "ТЗ": ["тз"],
}
_BENEFIT_LOOKUP = {raw: norm for norm, raws in BENEFIT_RULES.items() for raw in raws}


def normalize_benefit(value: str) -> tuple[str, str]:
    """Return (normalised value, rule). Unknown spellings are kept as 'unrecognized' (never guessed)."""
    v = clean_text(value or "").lower()
    if v == "":
        return "unknown", "empty"
    if v in _BENEFIT_LOOKUP:
        return _BENEFIT_LOOKUP[v], "exact" if v == _BENEFIT_LOOKUP[v].lower() else "spelling_variant"
    return "unrecognized", "no_rule"
