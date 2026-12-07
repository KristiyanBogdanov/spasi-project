"""Daily sync loop. Implemented but OFF by default (L-01/L-04): it refuses to run when disabled."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..config import Settings
from .runtime import EtlError, say

TZ = ZoneInfo("Europe/Sofia")


def next_run(now: datetime, daily_at: str) -> datetime:
    hour, minute = (int(x) for x in daily_at.split(":"))
    candidate = now.astimezone(TZ).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now.astimezone(TZ):
        candidate += timedelta(days=1)
    return candidate


def run_scheduler(settings: Settings, sleep=time.sleep, now=lambda: datetime.now(TZ), max_runs: int | None = None) -> int:
    from .sync_runner import run_sync_command

    if not settings.scheduler_enabled:
        say("scheduler", "SYNC_SCHEDULER_ENABLED=false: the scheduler is disabled and exits without contacting the portal")
        return 0
    say(
        "scheduler",
        f"enabled: daily incremental sync at {settings.sync_daily_at} Europe/Sofia"
        + ("; monthly recheck on day 1" if settings.sync_monthly_recheck else ""),
    )
    runs = 0
    while max_runs is None or runs < max_runs:
        due = next_run(now(), settings.sync_daily_at)
        say("scheduler", f"next run at {due.isoformat(timespec='minutes')}")
        while True:
            remaining = (due - now()).total_seconds()
            if remaining <= 0:
                break
            sleep(min(remaining, 300))
        mode = "recheck" if settings.sync_monthly_recheck and due.day == 1 else "incremental"
        try:
            code = run_sync_command(settings, mode=mode)
            say("scheduler", f"sync finished with exit code {code}")
        except EtlError as exc:
            say("scheduler", f"sync failed: {exc.code}")
        except Exception as exc:  # noqa: BLE001 - the loop must survive one bad run
            say("scheduler", f"sync failed: {type(exc).__name__}")
        runs += 1
    return 0
