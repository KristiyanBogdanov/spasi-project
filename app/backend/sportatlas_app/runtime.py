"""Process-wide state: live database, bootstrap progress, the single-run lock and the scheduler."""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db
from . import logs
from .config import Settings

log = logs.get("runtime")
SOFIA = ZoneInfo("Europe/Sofia")


class Runtime:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.state = "ready" if db.quick_check(settings.db_path) else "bootstrapping"
        self.progress: dict | None = None
        self.run_lock = threading.Lock()  # only one sync/build at a time (spec §7.2)
        self._tasks: list[asyncio.Task] = []

    # ---------- database ----------
    def db_ready(self) -> bool:
        return db.quick_check(self.settings.db_path)

    @contextmanager
    def connection(self):
        conn = db.connect_ro(self.settings.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def set_progress(self, step: str, done: int, total: int) -> None:
        self.progress = {"step": step, "done": done, "total": total}

    def status(self) -> dict:
        out = {"state": self.state, "progress": self.progress if self.state == "bootstrapping" else None,
               "last_checked_at": None, "last_published_at": None, "latest_version": None, "last_run": None}
        if self.db_ready():
            try:
                with self.connection() as conn:
                    meta = db.get_meta(conn)
                    out["last_checked_at"] = meta.get("last_checked_at")
                    out["last_published_at"] = meta.get("last_published_at")
                    row = conn.execute("SELECT label FROM versions ORDER BY as_of DESC LIMIT 1").fetchone()
                    out["latest_version"] = row["label"] if row else None
                    run = conn.execute("SELECT status, reason_code FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()
                    if run:
                        out["last_run"] = {"status": run["status"], "reason_code": run["reason_code"]}
            except sqlite3.Error:
                pass
            if self.state == "bootstrapping":
                self.state = "ready"
                out["state"] = "ready"
                out["progress"] = None
        return out

    # ---------- background work ----------
    def start(self) -> None:
        """Start the bootstrap (when there is no database) and the daily scheduler."""
        loop = asyncio.get_running_loop()
        if not self.db_ready():
            self.state = "bootstrapping"
            self._tasks.append(loop.create_task(self._bootstrap()))
        if self.settings.sync_enabled:
            self._tasks.append(loop.create_task(self._scheduler()))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass

    async def _bootstrap(self) -> None:
        from .etl import orchestrate

        try:
            ok = await asyncio.to_thread(orchestrate.bootstrap, self.settings, self)
            self.state = "ready" if ok else "failed"
        except Exception:  # noqa: BLE001 - a failed bootstrap must not kill the server
            log.exception("[bootstrap] failed")
            self.state = "failed"

    def next_daily_run(self, now: datetime) -> datetime:
        hh, mm = (int(x) for x in self.settings.sync_daily_at.split(":"))
        local = now.astimezone(SOFIA)
        target = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= local:
            target += timedelta(days=1)
        return target

    async def _scheduler(self) -> None:
        from .etl import orchestrate

        await asyncio.sleep(self.settings.first_check_delay_s)
        while True:
            if self.db_ready() and self.state != "bootstrapping":
                try:
                    await asyncio.to_thread(orchestrate.daily_check, self.settings, self)
                except Exception:  # noqa: BLE001
                    log.exception("[sync] daily check failed")
            now = datetime.now(SOFIA)
            delay = (self.next_daily_run(now) - now).total_seconds()
            await asyncio.sleep(max(60.0, delay))
