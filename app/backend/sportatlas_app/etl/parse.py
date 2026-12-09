"""Accepted CSV payload -> allowlisted rows (spec §4.2, §4.5, §6.1).

Personal and other non-allowlisted columns are read only to be dropped. The EIK column is used once to
count distinct legal entities of a main version and is then discarded.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sportatlas.normalize import eik_check, parse_registry_date, split_registration_no
from sportatlas.parsing import clean_text, parse_csv_bytes, to_canonical
from sportatlas.reasons import classify_reason
from sportatlas.titles import ACTIVE, DELETED

MAIN_COLUMNS = ["row_no", "registration_no", "regno_valid", "prefix", "club_name", "sport_raw", "federation_raw",
                "seat_raw", "municipality_raw", "district_raw", "registration_date"]
DELETION_COLUMNS = ["row_no", "registration_no", "club_name", "stated_deletion_date", "reason_category", "sport_raw",
                    "seat_raw"]


@dataclass
class MainPayload:
    rows: pd.DataFrame  # MAIN_COLUMNS only
    legal_entities: int


def _clean(series: pd.Series) -> pd.Series:
    return series.fillna("").map(clean_text)


def normalised_eik(value: str) -> str | None:
    """9-digit valid -> itself; shorter and valid after left-padding with zeros -> padded; else None."""
    status = eik_check(value)
    if status == "valid9":
        return value
    if status == "short":
        padded = value.zfill(9)
        if eik_check(padded) == "valid9":
            return padded
    return None


def parse_main(body: bytes) -> MainPayload:
    parsed = parse_csv_bytes(body)
    df = to_canonical(parsed, ACTIVE)
    eik = _clean(df["eik"])
    legal = {e for e in (normalised_eik(x) for x in eik) if isinstance(e, str) and e}
    out = pd.DataFrame({"row_no": df["row_no"].astype(int)})
    out["registration_no"] = _clean(df["registration_no"])
    parts = out["registration_no"].map(split_registration_no)
    out["prefix"] = parts.map(lambda p: p[0])
    out["regno_valid"] = out["prefix"].notna()
    out["club_name"] = _clean(df["club_name"])
    out["sport_raw"] = _clean(df["sport"])
    out["federation_raw"] = _clean(df["federation_name"])
    out["seat_raw"] = _clean(df["seat"])
    out["municipality_raw"] = _clean(df["municipality"])
    out["district_raw"] = _clean(df["district"])
    out["registration_date"] = df["registration_date"].fillna("").map(lambda v: parse_registry_date(v)[0])
    del df, eik, parsed
    return MainPayload(out[MAIN_COLUMNS].reset_index(drop=True), len(legal))


def parse_deletions(body: bytes) -> pd.DataFrame:
    parsed = parse_csv_bytes(body)
    df = to_canonical(parsed, DELETED)
    out = pd.DataFrame({"row_no": df["row_no"].astype(int)})
    out["registration_no"] = _clean(df["registration_no"])
    out["club_name"] = _clean(df["club_name"])
    out["stated_deletion_date"] = df["deletion_date"].fillna("").map(lambda v: parse_registry_date(v)[0])
    # the free-text reason is classified and dropped immediately
    out["reason_category"] = _clean(df["deletion_reason"]).map(classify_reason)
    out["sport_raw"] = _clean(df["sport"])
    out["seat_raw"] = _clean(df["seat"])
    del df, parsed
    return out[DELETION_COLUMNS].reset_index(drop=True)


def parse_payload(kind: str, body: bytes):
    if kind == ACTIVE:
        return parse_main(body)
    if kind == DELETED:
        return parse_deletions(body)
    raise ValueError(f"unsupported resource type {kind}")
