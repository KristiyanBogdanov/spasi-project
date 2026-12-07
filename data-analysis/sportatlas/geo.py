"""Geographic normalisation against the official EKATTE classifier (NSI)."""
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .parsing import clean_text

# The registry uses its own labels for the two Sofia districts; EKATTE calls them
# 'София (столица)' (SOF) and 'София' (SFO). A bare 'София' is deliberately NOT mapped (ambiguous).
DISTRICT_ALIASES = {
    "софия-град": "SOF",
    "софия град": "SOF",
    "софия (столица)": "SOF",
    "софия-област": "SFO",
    "софия област": "SFO",
    "софийска": "SFO",
    "софийска област": "SFO",
}
AMBIGUOUS_DISTRICTS = {"софия"}
_SEAT_RE = re.compile(r"^(гр\.|с\.|гр |с |град |село |ман\.)\s*(.+)$", re.IGNORECASE)
_NON_SETTLEMENT_RE = re.compile(r"^(кв\.|ж\.к\.|жк |к\.к\.|м\.|стадион )", re.IGNORECASE)
_TYPE_MAP = {"гр.": "гр.", "гр": "гр.", "град": "гр.", "с.": "с.", "с": "с.", "село": "с.", "ман.": "ман."}


def norm_name(value: str) -> str:
    """Case-fold, unify dashes/quotes/spaces and strip trailing punctuation. No fuzzy changes."""
    v = clean_text(value or "").lower().replace("_x000d_", " ")
    v = re.sub(r"[‐‑‒–—]", "-", v)
    v = re.sub(r"\s*-\s*", "-", v)
    v = re.sub(r"[\"'„“”«»]", "", v)
    v = re.sub(r"[,.;:]+$", "", v)
    return re.sub(r"\s+", " ", v).strip()


def parse_seat(seat: str) -> tuple[str | None, str, str]:
    """Split 'гр. София' into (type, normalised name, kind); kind in settlement|no_type|non_settlement|empty."""
    s = clean_text(seat or "")
    if s == "":
        return None, "", "empty"
    if _NON_SETTLEMENT_RE.match(s):
        return None, norm_name(s), "non_settlement"
    m = _SEAT_RE.match(s)
    if m:
        return _TYPE_MAP[m.group(1).strip().lower()], norm_name(m.group(2)), "settlement"
    return None, norm_name(s), "no_type"


def norm_municipality(value: str) -> str:
    v = norm_name(value)
    v = re.sub(r"^(гр\.|общ\.|община)\s*", "", v)
    tokens = v.split(" ")
    half = len(tokens) // 2
    if len(tokens) >= 2 and len(tokens) % 2 == 0 and tokens[:half] == tokens[half:]:
        v = " ".join(tokens[:half])  # 'пловдив пловдив' -> 'пловдив' (duplicated cell content)
    return v


def _read_json(zf: zipfile.ZipFile, name: str) -> list[dict]:
    return [r for r in json.loads(zf.read(name).decode("utf-8")) if "Данните са актуални към" not in r]


@dataclass
class Ekatte:
    settlements: pd.DataFrame  # ekatte, type, name, name_norm, municipality_code, district_code, historical_name
    municipalities: pd.DataFrame  # municipality_code, name, name_norm, district_code
    districts: pd.DataFrame  # district_code, name, name_norm
    version: str
    data_as_of: str

    def __post_init__(self):
        s = self.settlements
        self._by_name = {k: g for k, g in s.groupby("name_norm")}
        self._district_by_name = dict(zip(self.districts["name_norm"], self.districts["district_code"]))
        self._mun_by_name: dict[str, list[tuple[str, str]]] = {}
        for code, name, dcode in self.municipalities[["municipality_code", "name_norm", "district_code"]].itertuples(index=False):
            self._mun_by_name.setdefault(name, []).append((code, dcode))

    def district_code(self, value: str) -> tuple[str | None, str]:
        n = norm_name(value)
        if n == "":
            return None, "empty"
        if n in AMBIGUOUS_DISTRICTS:
            return None, "ambiguous"
        if n in DISTRICT_ALIASES:
            return DISTRICT_ALIASES[n], "alias"
        if n in self._district_by_name:
            return self._district_by_name[n], "exact"
        return None, "unmatched"

    def municipality_candidates(self, value: str) -> list[tuple[str, str]]:
        return self._mun_by_name.get(norm_municipality(value), [])

    def settlement_candidates(self, stype: str | None, name_norm: str) -> pd.DataFrame:
        g = self._by_name.get(name_norm)
        if g is None:
            return self.settlements.iloc[0:0]
        return g if stype is None else g[g["type"] == stype]


def load_ekatte(zip_path: Path, older_archives: list[Path] | None = None) -> Ekatte:
    """Load one EKATTE archive; names used in older archives are added as historical aliases."""
    with zipfile.ZipFile(zip_path) as zf:
        atte = pd.DataFrame(_read_json(zf, "ek_atte.json"))
        obst = pd.DataFrame(_read_json(zf, "ek_obst.json"))
        obl = pd.DataFrame(_read_json(zf, "ek_obl.json"))
        raw = json.loads(zf.read("ek_atte.json").decode("utf-8"))
        as_of = next((r["Данните са актуални към"] for r in raw if "Данните са актуални към" in r), "")
    sett = pd.DataFrame({"ekatte": atte["ekatte"], "type": atte["t_v_m"], "name": atte["name"],
                         "name_norm": atte["name"].map(norm_name), "municipality_code": atte["obshtina"],
                         "district_code": atte["oblast"], "historical_name": False})
    for older in older_archives or []:
        with zipfile.ZipFile(older) as zf:
            old = pd.DataFrame(_read_json(zf, "ek_atte.json"))
        merged = old.merge(atte[["ekatte", "name", "t_v_m"]], on="ekatte", suffixes=("_old", ""))
        changed = merged[(merged["name_old"] != merged["name"]) | (merged["t_v_m_old"] != merged["t_v_m"])]
        extra = pd.DataFrame({"ekatte": changed["ekatte"], "type": changed["t_v_m_old"], "name": changed["name_old"],
                              "name_norm": changed["name_old"].map(norm_name), "municipality_code": changed["obshtina"],
                              "district_code": changed["oblast"], "historical_name": True})
        sett = pd.concat([sett, extra], ignore_index=True).drop_duplicates(["ekatte", "type", "name_norm"])
    mun = pd.DataFrame({"municipality_code": obst["obshtina"], "name": obst["name"],
                        "name_norm": obst["name"].map(norm_name), "district_code": obst["obshtina"].str[:3]})
    dist = pd.DataFrame({"district_code": obl["oblast"], "name": obl["name"], "name_norm": obl["name"].map(norm_name)})
    return Ekatte(sett, mun, dist, version=zip_path.stem, data_as_of=as_of)


def match_location(ek: Ekatte, seat: str, municipality: str, district: str) -> dict:
    """Hierarchical, rule-based match of (seat, municipality, district) to EKATTE codes.

    Never assigns a settlement code from a name alone when the name is not unique in the scope
    confirmed by at least one of the two other stated levels.
    """
    out = {"settlement_ekatte": None, "municipality_code": None, "district_code": None,
           "geo_level": "unknown", "geo_method": "unmatched", "geo_flags": ""}
    flags: list[str] = []
    d_code, d_how = ek.district_code(district)
    if d_how in ("ambiguous", "unmatched"):
        flags.append(f"district_{d_how}")
    m_cands = ek.municipality_candidates(municipality)
    m_in_d = [c for c in m_cands if c[1] == d_code] if d_code else []
    stype, sname, skind = parse_seat(seat)
    cands = ek.settlement_candidates(stype, sname) if skind in ("settlement", "no_type") else ek.settlements.iloc[0:0]
    if skind == "non_settlement":
        flags.append("seat_is_not_a_settlement")
    if skind == "no_type":
        flags.append("seat_without_type")
    m_codes = {c[0] for c in m_cands}

    def assign(row, method):
        out.update({"settlement_ekatte": row["ekatte"], "municipality_code": row["municipality_code"],
                    "district_code": row["district_code"], "geo_level": "settlement", "geo_method": method})
        if row["historical_name"]:
            flags.append("historical_settlement_name")
        if d_code and row["district_code"] != d_code:
            flags.append("district_corrected")
        if clean_text(municipality or "") == "":
            flags.append("municipality_empty_filled")
        elif row["municipality_code"] not in m_codes:
            flags.append("municipality_corrected")

    all3 = cands[cands["municipality_code"].isin(m_codes) & (cands["district_code"] == d_code)] if d_code else cands.iloc[0:0]
    in_d = cands[cands["district_code"] == d_code] if d_code else cands.iloc[0:0]
    in_m = cands[cands["municipality_code"].isin(m_codes)]
    if len(all3) == 1:
        assign(all3.iloc[0], "exact")
    elif len(in_d) == 1:
        assign(in_d.iloc[0], "settlement+district")
    elif len(in_m) == 1:
        assign(in_m.iloc[0], "settlement+municipality")
    else:
        if len(in_d) > 1 or len(in_m) > 1 or len(all3) > 1:
            flags.append("settlement_ambiguous")
        elif len(cands) >= 1:
            flags.append("seat_conflicts_with_stated_area")
        elif skind in ("settlement", "no_type"):
            flags.append("settlement_not_found")
        if len(m_in_d) == 1:
            out.update({"municipality_code": m_in_d[0][0], "district_code": d_code,
                        "geo_level": "municipality", "geo_method": "municipality+district"})
        elif d_code:
            out.update({"district_code": d_code, "geo_level": "district", "geo_method": "district_only"})
            if clean_text(municipality or "") != "":
                flags.append("municipality_unmatched")
    out["geo_flags"] = "|".join(flags)
    return out


def match_seat_only(ek: Ekatte, seat: str) -> dict:
    """For records with a seat but no municipality/district (deleted lists): only nationally unique names."""
    out = {"settlement_ekatte": None, "municipality_code": None, "district_code": None,
           "geo_level": "unknown", "geo_method": "unmatched", "geo_flags": ""}
    stype, sname, skind = parse_seat(seat)
    if skind != "settlement":
        out["geo_flags"] = "seat_" + skind
        return out
    cands = ek.settlement_candidates(stype, sname)
    if len(cands) == 1:
        row = cands.iloc[0]
        out.update({"settlement_ekatte": row["ekatte"], "municipality_code": row["municipality_code"],
                    "district_code": row["district_code"], "geo_level": "settlement",
                    "geo_method": "unique_settlement_name"})
    elif len(cands) > 1:
        out["geo_flags"] = f"ambiguous_name:{len(cands)}_candidates"
    else:
        out["geo_flags"] = "settlement_not_found"
    return out
