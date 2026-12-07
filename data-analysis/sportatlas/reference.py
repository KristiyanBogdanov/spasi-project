"""Validation helpers for the NSI reference files (EKATTE archives, boundary archives)."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile

MIN_SETTLEMENTS = 5000  # the classifier holds ~5.2k settlements; fewer means a truncated export
SEVEN_ZIP_MAGIC = b"7z\xbc\xaf\x27\x1c"
_FOOTER_KEY = "Данните са актуални към"


def is_7z(body: bytes) -> bool:
    return body[:6] == SEVEN_ZIP_MAGIC


def codes_sha256(codes) -> str:
    """Hash of a sorted list of official codes (used to pin the content of a reference file)."""
    return hashlib.sha256("\n".join(sorted(str(c) for c in codes)).encode("utf-8")).hexdigest()


def inspect_ekatte_zip(body: bytes, min_settlements: int = MIN_SETTLEMENTS, min_municipalities: int = 200) -> dict:
    info = {"valid": False, "problems": [], "counts": {}, "data_as_of": {}, "code_hashes": {}}
    try:
        zf = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile:
        info["problems"].append("not_a_zip")
        return info
    names = set(zf.namelist())
    for required in ("ek_atte.json", "ek_obst.json", "ek_obl.json"):
        if required not in names:
            info["problems"].append(f"missing:{required}")
    for name in sorted(n for n in names if n.endswith(".json")):
        try:
            data = json.loads(zf.read(name).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            info["problems"].append(f"unparseable:{name}")
            continue
        records = [r for r in data if _FOOTER_KEY not in r]
        footer = [r for r in data if _FOOTER_KEY in r]
        info["counts"][name] = len(records)
        if footer:
            info["data_as_of"][name] = footer[0].get(_FOOTER_KEY)
        key = {"ek_obl.json": "oblast", "ek_obst.json": "obshtina"}.get(name)
        if key and all(key in r for r in records):
            info["code_hashes"][name] = codes_sha256(r[key] for r in records)
    if info["counts"].get("ek_atte.json", 0) < min_settlements:
        info["problems"].append(f"ek_atte_truncated:{info['counts'].get('ek_atte.json', 0)}_records")
    if info["counts"].get("ek_obst.json", 0) < min_municipalities:
        info["problems"].append("ek_obst_truncated")
    info["valid"] = not info["problems"]
    return info
