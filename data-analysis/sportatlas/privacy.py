"""Automatic checks that public artefacts contain no personal or entity-level registry data."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .common import CONFIG_DIR
from .parsing import clean_text

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\d.,/-])(?:\+359|00359|0)[\s-]?8[789][\s-]?\d(?:[\s-]?\d){6}(?![\d])")
TEXT_SUFFIXES = {".md", ".csv", ".json", ".txt", ".geojson"}
# addresses of institutions legitimately quoted in documentation (not registry contact data)
EMAIL_ALLOWLIST = {"noreply@anthropic.com"}


def load_policy() -> dict:
    return json.loads((CONFIG_DIR / "export_policy.json").read_text(encoding="utf-8"))


def build_sensitive_index(frames: list) -> dict[str, set[str]]:
    """Collect exact sensitive strings from raw private frames (original column names)."""
    index = {"representation": set(), "address": set(), "contact": set(), "club_name": set(), "eik": set()}
    cols = {"Представителство": "representation", "Председател": "representation", "Адрес": "address",
            "Телефон, GSM за контакти": "contact", "e-mail": "contact", "Наименование на СК": "club_name", "ЕИК": "eik"}
    for df in frames:
        for col, kind in cols.items():
            if col not in df.columns:
                continue
            for v in df[col].dropna().map(clean_text).unique():
                if kind == "eik":
                    if v.isdigit() and len(v) >= 9:
                        index[kind].add(v)
                elif kind == "club_name":
                    if len(v) >= 14 and " " in v:
                        index[kind].add(v.lower())
                elif len(v) >= 8:
                    index[kind].add(v.lower())
    # an 'address' cell that only repeats the settlement/municipality/district name is not sensitive
    place_names: set[str] = set()
    for df in frames:
        for col in ("Седалище", "Община", "наименование на област"):
            if col in df.columns:
                place_names |= {clean_text(v).lower() for v in df[col].dropna().unique()}
    index["address"] -= place_names
    return index


def scan_text(text: str, index: dict[str, set[str]] | None = None) -> list[dict]:
    hits = []
    for m in EMAIL_RE.finditer(text):
        if m.group(0).lower() not in EMAIL_ALLOWLIST:
            hits.append({"kind": "email_pattern", "position": m.start()})
    for m in PHONE_RE.finditer(text):
        hits.append({"kind": "phone_pattern", "position": m.start()})
    if index:
        low = text.lower()
        tokens = set(re.findall(r"(?<!\d)\d{9,13}(?!\d)", text))
        for t in tokens & index["eik"]:
            hits.append({"kind": "registry_eik_value", "position": text.find(t)})
        for kind in ("representation", "address", "contact", "club_name"):
            for value in index[kind]:
                if value in low:
                    hits.append({"kind": f"registry_{kind}_value", "position": low.find(value)})
    return hits


def scan_csv_header(path: Path, forbidden: set[str]) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh), [])
    return [{"kind": "forbidden_column", "column": h} for h in header if h in forbidden]


def scan_paths(paths: list[Path], index: dict[str, set[str]] | None = None) -> list[dict]:
    """Scan files; returns findings WITHOUT echoing the sensitive value itself."""
    forbidden = set(load_policy()["forbidden_column_names"])
    findings = []
    for path in paths:
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        hits = scan_text(text, index)
        if path.suffix.lower() == ".csv":
            hits += scan_csv_header(path, forbidden)
        for h in hits:
            line = text.count("\n", 0, h["position"]) + 1 if "position" in h else 1
            findings.append({"file": str(path), "kind": h["kind"], "line": line, "column": h.get("column", "")})
    return findings
