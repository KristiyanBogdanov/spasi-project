"""Shared paths, configuration and small helpers."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("SPORTATLAS_CONFIG_DIR", ROOT / "config"))
DATA_DIR = Path(os.environ.get("SPORTATLAS_DATA_DIR", ROOT / "data"))
RAW_PRIVATE = DATA_DIR / "raw" / "private"
PROCESSED_PRIVATE = Path(os.environ.get("SPORTATLAS_PROCESSED_DIR", DATA_DIR / "processed" / "private"))
PUBLIC_DIR = DATA_DIR / "public"
REPORTS_DIR = Path(os.environ.get("SPORTATLAS_REPORTS_DIR", ROOT / "reports"))
TABLES_DIR = REPORTS_DIR / "tables"
FIGURES_DIR = REPORTS_DIR / "figures"
REPORTS_PRIVATE = REPORTS_DIR / "private"

EGOV_RAW = RAW_PRIVATE / "egov"
LOCAL_REF_RAW = RAW_PRIVATE / "local_reference"
NSI_RAW = RAW_PRIVATE / "nsi"

LOCAL_TZ = "Europe/Sofia"


def load_config() -> dict:
    with open(CONFIG_DIR / "sources.json", encoding="utf-8") as fh:
        return json.load(fh)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write via a temporary file + rename so readers never see partial files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def atomic_write_json(path: Path, obj) -> None:
    atomic_write_bytes(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"))


def ensure_dirs() -> None:
    for p in (RAW_PRIVATE, PROCESSED_PRIVATE, PUBLIC_DIR, TABLES_DIR, FIGURES_DIR, REPORTS_PRIVATE):
        p.mkdir(parents=True, exist_ok=True)
