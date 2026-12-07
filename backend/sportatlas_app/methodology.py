"""Versioned methodology parameters shared by the ETL and the API (no numbers from the reports)."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any

PROJECTION_VERSION = "projection-1.0"
BUNDLE_FORMAT = "1"


@lru_cache(maxsize=1)
def load_methodology() -> dict[str, Any]:
    text = resources.files("sportatlas_app").joinpath("methodology.json").read_text(encoding="utf-8")
    return json.loads(text)


def methodology_version() -> str:
    return str(load_methodology()["version"])
