"""Settings read from the environment and validated at start-up.

An invalid value stops the service with a clear message instead of being silently replaced.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

OWNER_ROLE = "sportatlas_owner"
API_ROLE = "sportatlas_api"
USER_AGENT_TEMPLATE = "SportAtlasBG/{version} (academic project)"


class ConfigError(ValueError):
    """Raised for an invalid environment value."""


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in ("true", "1", "yes", "on"):
        return True
    if value in ("false", "0", "no", "off"):
        return False
    raise ConfigError(f"{name} must be true or false, got {raw!r}")


def _int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    return default if raw is None or raw.strip() == "" else raw.strip()


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    owner_password: str
    api_password: str
    data_dir: Path
    catalog_enabled: bool
    scheduler_enabled: bool
    sync_daily_at: str
    sync_monthly_recheck: bool
    bootstrap_source: str
    bootstrap_offline: bool
    bootstrap_allow_partial: bool
    http_min_interval_s: float
    rate_limit_per_minute: int
    rate_limit_export_per_minute: int
    revision_retention: int
    operator_contact: str
    log_level: str
    cors_dev_origin: str
    trusted_proxy_hosts: tuple[str, ...]
    fixture_scenario: str

    def _url(self, role: str, password: str) -> str:
        return f"postgresql+psycopg://{role}:{quote(password, safe='')}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def owner_url(self) -> str:
        return self._url(OWNER_ROLE, self.owner_password)

    @property
    def api_url(self) -> str:
        return self._url(API_ROLE, self.api_password)

    # --- data directory layout (private zone, never served) ---
    @property
    def egov_raw(self) -> Path:
        return self.data_dir / "raw" / "private" / "egov"

    @property
    def nsi_raw(self) -> Path:
        return self.data_dir / "raw" / "private" / "nsi"

    @property
    def processed(self) -> Path:
        return self.data_dir / "processed" / "private"

    @property
    def work(self) -> Path:
        return self.data_dir / "work"

    @property
    def bundles(self) -> Path:
        return self.work / "bundles"

    @property
    def state_dir(self) -> Path:
        return self.work / "state"


def load_settings() -> Settings:
    interval_raw = _str("HTTP_MIN_INTERVAL_S", "1.0")
    try:
        interval = float(interval_raw)
    except ValueError as exc:
        raise ConfigError(f"HTTP_MIN_INTERVAL_S must be a number, got {interval_raw!r}") from exc
    if interval < 1.0:
        raise ConfigError("HTTP_MIN_INTERVAL_S must be at least 1.0 (at most one request per second to the portal)")
    source = _str("BOOTSTRAP_SOURCE", "portal")
    if source not in ("portal", "fixture"):
        raise ConfigError(f"BOOTSTRAP_SOURCE must be 'portal' or 'fixture', got {source!r}")
    daily_at = _str("SYNC_DAILY_AT", "03:00")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", daily_at):
        raise ConfigError(f"SYNC_DAILY_AT must be HH:MM (Europe/Sofia), got {daily_at!r}")
    level = _str("LOG_LEVEL", "INFO").upper()
    if level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        raise ConfigError(f"LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR, got {level!r}")
    contact = _str("OPERATOR_CONTACT", "")
    if len(contact) > 200:
        raise ConfigError("OPERATOR_CONTACT is limited to 200 characters")
    return Settings(
        db_host=_str("POSTGRES_HOST", "db"),
        db_port=_int("POSTGRES_PORT", 5432, 1, 65535),
        db_name=_str("POSTGRES_DB", "sportatlas"),
        owner_password=_str("POSTGRES_OWNER_PASSWORD", "change-me-owner"),
        api_password=_str("POSTGRES_API_PASSWORD", "change-me-api"),
        data_dir=Path(_str("SPORTATLAS_DATA_DIR", "/data")),
        catalog_enabled=_bool("CATALOG_ENABLED", False),
        scheduler_enabled=_bool("SYNC_SCHEDULER_ENABLED", False),
        sync_daily_at=daily_at,
        sync_monthly_recheck=_bool("SYNC_MONTHLY_RECHECK", False),
        bootstrap_source=source,
        bootstrap_offline=_bool("BOOTSTRAP_OFFLINE", False),
        bootstrap_allow_partial=_bool("BOOTSTRAP_ALLOW_PARTIAL", False),
        http_min_interval_s=interval,
        rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 300, 1, 100000),
        rate_limit_export_per_minute=_int("RATE_LIMIT_EXPORT_PER_MINUTE", 30, 1, 100000),
        revision_retention=_int("REVISION_RETENTION", 5, 1, 100),
        operator_contact=contact,
        log_level=level,
        cors_dev_origin=_str("CORS_DEV_ORIGIN", ""),
        trusted_proxy_hosts=tuple(h for h in _str("TRUSTED_PROXY_HOSTS", "web").split(",") if h),
        fixture_scenario=_str("FIXTURE_SCENARIO", "base"),
    )
