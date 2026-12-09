"""Settings from environment variables (spec §18)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from sportatlas.common import CONFIG_DIR

REPO_ROOT = Path(__file__).resolve().parents[3]


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _default_static_dir() -> Path:
    env = os.environ.get("SPORTATLAS_STATIC_DIR")
    if env:
        return Path(env)
    return REPO_ROOT / "app" / "frontend" / "dist"


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("SPORTATLAS_DATA_DIR", REPO_ROOT / "data")))
    port: int = field(default_factory=lambda: int(os.environ.get("PORT", "8080")))
    sync_enabled: bool = field(default_factory=lambda: _bool(os.environ.get("SYNC_ENABLED"), True))
    sync_daily_at: str = field(default_factory=lambda: os.environ.get("SYNC_DAILY_AT", "03:00"))
    log_level: str = field(default_factory=lambda: os.environ.get("LOG_LEVEL", "info"))
    static_dir: Path = field(default_factory=_default_static_dir)
    # first daily check after start-up (seconds); spec: 5 minutes
    first_check_delay_s: int = field(default_factory=lambda: int(os.environ.get("SYNC_FIRST_CHECK_DELAY_S", "300")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sportatlas.sqlite"

    @property
    def db_new_path(self) -> Path:
        return self.data_dir / "sportatlas.sqlite.new"

    @property
    def reference_dir(self) -> Path:
        return self.data_dir / "reference"

    @property
    def geo_dir(self) -> Path:
        return self.data_dir / "geo"

    @property
    def work_dir(self) -> Path:
        return self.data_dir / "work"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.reference_dir, self.geo_dir, self.work_dir, self.logs_dir):
            p.mkdir(parents=True, exist_ok=True)


def sources_config() -> dict:
    with open(CONFIG_DIR / "sources.json", encoding="utf-8") as fh:
        return json.load(fh)


def reviewed_exclusions() -> dict[str, dict]:
    path = CONFIG_DIR / "reviewed_exclusions.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(e["resource_id"]): e for e in data.get("exclusions", [])}


def export_policy() -> dict:
    return json.loads((CONFIG_DIR / "export_policy.json").read_text(encoding="utf-8"))
