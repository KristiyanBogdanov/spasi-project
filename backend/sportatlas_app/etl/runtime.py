"""Process-level setup shared by all ETL commands.

The analysis package resolves its directories from the environment at import time, so the
environment is prepared here before ``sportatlas`` is imported anywhere.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from .. import __version__
from ..config import USER_AGENT_TEMPLATE, Settings

LOG = logging.getLogger("sportatlas.etl")


def prepare_environment(settings: Settings) -> None:
    """Point the analysis package at the private data directory (never at the analysis archive).

    In-process code always passes explicit paths taken from ``Settings``; the environment matters for
    the pipeline subprocesses, which resolve their directories at import time.
    """
    os.environ["SPORTATLAS_DATA_DIR"] = str(settings.data_dir)
    os.environ.setdefault("SPORTATLAS_REPORTS_DIR", str(settings.work / "reports"))
    os.environ["SPORTATLAS_SKIP_LOCAL_REFERENCE"] = "1"


def configure_logging(level: str) -> None:
    logging.basicConfig(level=getattr(logging, level), format="%(message)s", stream=sys.stdout, force=True)
    for noisy in ("pyogrio", "fiona", "rasterio", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def say(tag: str, message: str) -> None:
    """One log line per event; counters and identifiers only, never row values."""
    head, _, rest = tag.partition(" ")
    LOG.info("[%s] %s%s", head, f"{rest} " if rest else "", message)


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def source_config(settings: Settings) -> dict:
    """``config/sources.json`` with the runtime overrides (rate limit, user agent)."""
    from sportatlas.common import load_config

    cfg = load_config()
    cfg["http"]["min_interval_s"] = max(float(cfg["http"]["min_interval_s"]), settings.http_min_interval_s)
    cfg["http"]["user_agent"] = USER_AGENT_TEMPLATE.format(version=__version__)
    return cfg


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, obj) -> None:
    from sportatlas.common import atomic_write_json

    atomic_write_json(path, obj)


class EtlError(Exception):
    """A step failed; ``code`` is a sanitized reason code and ``hint`` tells the operator what to do."""

    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 1):
        super().__init__(message)
        self.code = code
        self.hint = hint
        self.exit_code = exit_code


def check_data_mode(settings: Settings) -> None:
    """One data directory holds either portal data or fixture data - never both.

    A synthetic run must not write its files into a cache of real registry data (or the reverse).
    """
    marker = settings.state_dir / "data_mode"
    if marker.exists():
        existing: str | None = marker.read_text(encoding="utf-8").strip()
    elif (settings.egov_raw / "state" / "sync_state.json").exists() or any(settings.nsi_raw.glob("*.zip")):
        existing = "portal"  # a cache created before the marker existed can only be real data
    else:
        existing = None
    if existing and existing != settings.bootstrap_source:
        raise EtlError(
            "data_dir_mode_mismatch",
            f"the data directory holds {existing} data but BOOTSTRAP_SOURCE is {settings.bootstrap_source}",
            "use a separate directory (SPORTATLAS_DATA_HOST_DIR) or the fixture stack: "
            "docker compose -p sportatlas-test -f compose.test.yaml up",
        )
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(settings.bootstrap_source + "\n", encoding="utf-8")
