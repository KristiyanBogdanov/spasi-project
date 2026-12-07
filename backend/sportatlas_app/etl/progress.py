"""Run journal: every bootstrap/sync run is recorded in ``ops.sync_run`` with sanitized step states.

Only identifiers, counters, reason codes and timings are stored - never row values.
"""

from __future__ import annotations

import json

from sqlalchemy import Engine, text

from .runtime import utc_now


class RunRecorder:
    def __init__(self, engine: Engine, kind: str, mode: str):
        self.engine = engine
        self.steps: list[dict] = []
        with engine.begin() as conn:
            self.run_id = conn.execute(
                text(
                    "INSERT INTO ops.sync_run (kind, mode, started_at, status) VALUES (:k, :m, now(), 'running') RETURNING run_id"
                ),
                {"k": kind, "m": mode},
            ).scalar_one()

    def step(self, name: str, state: str, counter: int | None = None, message: str = "") -> None:
        entry = {"step": name, "state": state, "at": utc_now(), "counter": counter, "message": message[:300]}
        for i, s in enumerate(self.steps):
            if s["step"] == name:
                self.steps[i] = {**entry, "started_at": s.get("started_at", s["at"])}
                break
        else:
            entry["started_at"] = entry["at"]
            self.steps.append(entry)
        with self.engine.begin() as conn:
            conn.execute(
                text("UPDATE ops.sync_run SET steps = CAST(:s AS jsonb) WHERE run_id = :r"),
                {"s": json.dumps(self.steps), "r": self.run_id},
            )

    def finish(
        self, status: str, counts: dict | None = None, reason_codes: list[str] | None = None, revision_id: str | None = None
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE ops.sync_run SET finished_at = now(), status = :st, counts = CAST(:c AS jsonb), "
                    "reason_codes = :rc, revision_id = :rev, steps = CAST(:s AS jsonb) WHERE run_id = :r"
                ),
                {
                    "st": status,
                    "c": json.dumps(counts or {}),
                    "rc": list(reason_codes or []),
                    "rev": revision_id,
                    "s": json.dumps(self.steps),
                    "r": self.run_id,
                },
            )

    def fail(self, code: str, message: str) -> None:
        if self.steps and self.steps[-1]["state"] == "running":
            self.steps[-1] = {**self.steps[-1], "state": "failed", "message": message[:300]}
        self.finish("error", {}, [code], None)
