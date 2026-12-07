"""Optional NSI module: parsing of the official population time series (31.12, by municipality)."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .geo import norm_name

NATIONAL_LABEL = "общо за страната"
DISTRICT_NAME_TO_CODE_OVERRIDES = {"софия (столица)": "SOF", "софия": "SFO", "софийска": "SFO"}
CENSUS_BASED_FROM = 2022  # sheets up to 2021 are pre-census estimates (NSI did not revise municipalities)


def _to_int(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    v = str(value).strip().replace(" ", "").replace(" ", "")
    if v in ("", "-", "–"):
        return 0
    return int(float(v)) if re.fullmatch(r"-?\d+(\.\d+)?", v) else None


def parse_population_workbook(path: Path, municipalities: pd.DataFrame, districts: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (rows, checks).

    rows: year, level (national/district/municipality), name, district_code, municipality_code, population
    Only the grand total column ('Общо - всичко') is read, so sex / urban-rural splits are never
    double counted. District rows are recognised by bold font; municipalities follow their district.
    """
    from openpyxl import load_workbook

    wb = load_workbook(path)
    d_lookup = {norm_name(n): c for n, c in zip(districts["name"], districts["district_code"])}
    d_lookup.update(DISTRICT_NAME_TO_CODE_OVERRIDES)
    m_lookup = {(d, norm_name(n)): c for c, n, d in zip(municipalities["municipality_code"], municipalities["name"], municipalities["district_code"])}
    rows, checks = [], []
    for ws in wb.worksheets:
        if not re.fullmatch(r"\d{4}", ws.title.strip()):
            continue
        year = int(ws.title.strip())
        start = None
        for r in range(1, 15):
            v = ws.cell(r, 1).value
            if isinstance(v, str) and norm_name(v) == NATIONAL_LABEL:
                start = r
                break
        if start is None:
            checks.append({"year": year, "problem": "national_row_not_found"})
            continue
        national = _to_int(ws.cell(start, 2).value)
        rows.append({"year": year, "level": "national", "name": "Общо за страната", "district_code": None,
                     "municipality_code": None, "population": national})
        current = None
        unmatched = []
        dob = []  # the two Dobrich municipalities are disambiguated by size (see below)
        for r in range(start + 1, ws.max_row + 1):
            cell = ws.cell(r, 1)
            name = cell.value
            if not isinstance(name, str) or not name.strip():
                continue
            pop = _to_int(ws.cell(r, 2).value)
            if pop is None:
                continue
            key = norm_name(name)
            if cell.font is not None and cell.font.b:
                current = d_lookup.get(key)
                if current is None:
                    unmatched.append(f"district:{name.strip()}")
                rows.append({"year": year, "level": "district", "name": name.strip(), "district_code": current,
                             "municipality_code": None, "population": pop})
                continue
            if current == "DOB" and key.startswith("добрич"):
                dob.append((len(rows), pop))
                code = None
            else:
                code = m_lookup.get((current, key))
                if code is None:
                    unmatched.append(f"municipality:{current}:{name.strip()}")
            rows.append({"year": year, "level": "municipality", "name": name.strip(), "district_code": current,
                         "municipality_code": code, "population": pop})
        # Dobrich: the sheet labels flip between years ('Добрич' is the rural municipality until 2024 and
        # the city in 2025). The city municipality (DOB28) is always the larger of the two rows.
        if len(dob) == 2:
            big, small = sorted(dob, key=lambda t: -t[1])
            rows[big[0]]["municipality_code"], rows[small[0]]["municipality_code"] = "DOB28", "DOB15"
        elif dob:
            unmatched.append(f"dobrich_rows:{len(dob)}")
        yr = [x for x in rows if x["year"] == year]
        d_sum = sum(x["population"] for x in yr if x["level"] == "district")
        m_sum = sum(x["population"] for x in yr if x["level"] == "municipality")
        m_codes = [x["municipality_code"] for x in yr if x["level"] == "municipality"]
        checks.append({"year": year, "reference_date": f"{year}-12-31", "national_total": national,
                       "districts": sum(x["level"] == "district" for x in yr), "sum_districts": d_sum,
                       "municipalities": len(m_codes), "municipalities_with_code": sum(c is not None for c in m_codes),
                       "duplicate_codes": len([c for c in m_codes if c]) - len({c for c in m_codes if c}),
                       "sum_municipalities": m_sum, "sums_match_national": d_sum == national and m_sum == national,
                       "unmatched": "|".join(unmatched),
                       "basis": "census_2021_based" if year >= CENSUS_BASED_FROM else "pre_census_estimate_unrevised"})
    return pd.DataFrame(rows), pd.DataFrame(checks)


def reference_year_for(snapshot_period_end: str, available_years: list[int]) -> int | None:
    """Latest 31.12 reference date that is not later than the snapshot date (no future data)."""
    ok = [y for y in available_years if f"{y}-12-31" <= snapshot_period_end]
    return max(ok) if ok else None
