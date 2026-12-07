"""Snapshot-to-snapshot comparison (observed states, not an assumed continuous register)."""
from __future__ import annotations

import pandas as pd

from .identity import name_key

KEY = "registration_no"
# canonical fields compared between snapshots -> column holding the comparable value
CANONICAL_FIELDS = {
    "club_name": "name_key",
    "settlement": "settlement_ekatte",
    "municipality": "municipality_code",
    "district": "district_code",
    "sport": "sport_canonical",
    "federation": "federation_canonical",
    "benefit": "benefit",
    "legal_entity": "legal_entity_id",
    "registration_date": "registration_date",
}
RAW_FIELDS = ["club_name", "seat", "municipality", "district", "sport", "federation_name", "benefit_raw", "eik",
              "certificate_no", "federation_admission", "osk_membership"]


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["name_key"] = out["club_name"].map(name_key)
    return out


def compute_transition(prev: pd.DataFrame, nxt: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Compare two prepared snapshots on the registration number.

    Returns (counters, detail). ``detail`` has one row per registration number with its status
    (unchanged / changed / appeared / disappeared) and the list of changed canonical fields.
    Rows without a well-formed registration number cannot be compared and are counted as unresolved.
    Balance identity on the comparable unit: n_next = n_prev + appeared - disappeared.
    """
    p, n = prev[prev["regno_valid"]], nxt[nxt["regno_valid"]]
    if p[KEY].duplicated().any() or n[KEY].duplicated().any():
        raise ValueError("registration numbers must be unique inside a snapshot")
    p, n = p.set_index(KEY), n.set_index(KEY)
    common = p.index.intersection(n.index)
    appeared = n.index.difference(p.index)
    disappeared = p.index.difference(n.index)
    changed_fields = pd.Series("", index=common, dtype=object)
    field_counts = {}
    any_canon = pd.Series(False, index=common)
    for field, col in CANONICAL_FIELDS.items():
        a, b = p.loc[common, col], n.loc[common, col]
        diff = ~((a == b) | (a.isna() & b.isna()))
        field_counts[f"changed_{field}"] = int(diff.sum())
        changed_fields[diff] = changed_fields[diff] + field + "|"
        any_canon |= diff
    any_raw = pd.Series(False, index=common)
    for col in RAW_FIELDS:
        any_raw |= p.loc[common, col].fillna("") != n.loc[common, col].fillna("")
    counters = {
        "n_prev": len(prev), "n_next": len(nxt),
        "n_prev_comparable": len(p), "n_next_comparable": len(n),
        "unresolved_prev": len(prev) - len(p), "unresolved_next": len(nxt) - len(n),
        "unchanged": int((~any_canon).sum()), "changed": int(any_canon.sum()),
        "appeared": len(appeared), "disappeared": len(disappeared),
        "raw_text_changed_only": int((any_raw & ~any_canon).sum()),
        **field_counts,
    }
    counters["balance_ok"] = counters["n_next_comparable"] == counters["n_prev_comparable"] + len(appeared) - len(disappeared)
    detail = pd.concat([
        pd.DataFrame({KEY: common, "status": ["changed" if c else "unchanged" for c in any_canon],
                      "changed_fields": changed_fields.str.rstrip("|").values}),
        pd.DataFrame({KEY: appeared, "status": "appeared", "changed_fields": ""}),
        pd.DataFrame({KEY: disappeared, "status": "disappeared", "changed_fields": ""}),
    ], ignore_index=True)
    return counters, detail
