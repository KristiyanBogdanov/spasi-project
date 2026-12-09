"""Bootstrap and daily check (implemented in milestone 2)."""
from __future__ import annotations

from .. import logs

log = logs.get("sync")


def bootstrap(settings, runtime) -> bool:
    log.error("[bootstrap] not implemented yet")
    return False


def daily_check(settings, runtime) -> None:
    log.info("[sync] daily check not implemented yet")
