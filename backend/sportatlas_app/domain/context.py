"""Revision, snapshot and dimension lookups shared by all queries."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import Connection, text

from ..api.errors import ApiError, invalid


@dataclass(frozen=True)
class Revision:
    revision_id: str
    is_current: bool
    data_mode: str
    degraded: bool
    published_at: datetime | None
    latest_active_label: str | None
    manifest: dict[str, Any]
    warnings: list[dict[str, Any]]
    current_revision_id: str


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    kind: str
    label: str
    precision: str
    sort_date: date
    period_start: date
    period_end: date
    seq: int
    row_count: int
    duplicate_of: str | None
    source_published_at: datetime | None
    resource_id: str

    def public(self) -> dict[str, Any]:
        return {"label": self.label, "precision": self.precision, "sort_date": self.sort_date.isoformat()}


@dataclass
class Dimensions:
    districts: dict[str, str]
    municipalities: dict[str, tuple[str, str]]  # code -> (name, district_code)
    sports: dict[str, dict[str, Any]]
    federations: dict[str, dict[str, Any]]
    active: list[Snapshot]
    deleted: list[Snapshot]
    by_label: dict[str, Snapshot] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_label = {s.label: s for s in self.active}

    @property
    def latest(self) -> Snapshot:
        return self.active[-1]


_DIM_CACHE: dict[str, Dimensions] = {}
_DIM_LOCK = threading.Lock()


def current_revision_id(conn: Connection) -> str | None:
    return conn.execute(text("SELECT revision_id FROM core.revision WHERE is_current")).scalar()


def resolve_revision(conn: Connection, requested: str | None) -> Revision:
    """Missing -> current. Unknown -> 404. Withdrawn -> 410. Never a silent fallback to the latest."""
    current = current_revision_id(conn)
    if current is None:
        raise ApiError(503, "no_published_data", "No data has been published yet; the initial load may still be running.")
    rid = requested or current
    row = (
        conn.execute(
            text(
                "SELECT revision_id, is_current, status, data_mode, degraded, published_at, latest_active_label, manifest, warnings "
                "FROM core.revision WHERE revision_id = :r"
            ),
            {"r": rid},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError(404, "unknown_revision", "This revision does not exist.", {"current_revision": current})
    if row["status"] == "withdrawn":
        raise ApiError(
            410,
            "revision_withdrawn",
            "This revision has been withdrawn and its data removed; its results cannot be reproduced.",
            {"current_revision": current},
        )
    return Revision(
        row["revision_id"],
        bool(row["is_current"]),
        row["data_mode"],
        bool(row["degraded"]),
        row["published_at"],
        row["latest_active_label"],
        row["manifest"],
        list(row["warnings"] or []),
        current,
    )


def _snapshot(row) -> Snapshot:
    return Snapshot(
        row["snapshot_id"],
        row["kind"],
        row["label"],
        row["precision"],
        row["sort_date"],
        row["period_start"],
        row["period_end"],
        row["seq"],
        row["row_count"],
        row["duplicate_of"],
        row["source_published_at"],
        row["resource_id"],
    )


def dimensions(conn: Connection, rev: Revision) -> Dimensions:
    """Dimensions of a revision are immutable, so they are cached per revision for the process lifetime."""
    cached = _DIM_CACHE.get(rev.revision_id)
    if cached is not None:
        return cached
    p = {"r": rev.revision_id}
    districts = {r.code: r.name for r in conn.execute(text("SELECT code, name FROM core.district WHERE revision_id = :r"), p)}
    municipalities = {
        r.code: (r.name, r.district_code)
        for r in conn.execute(text("SELECT code, name, district_code FROM core.municipality WHERE revision_id = :r"), p)
    }
    sports = {
        r["sport_id"]: dict(r)
        for r in conn.execute(
            text(
                "SELECT sport_id, canonical_name, prefixes, first_snapshot_id, last_snapshot_id, comparability, note "
                "FROM core.sport_category WHERE revision_id = :r"
            ),
            p,
        ).mappings()
    }
    federations = {
        r["federation_id"]: dict(r)
        for r in conn.execute(
            text(
                "SELECT federation_id, canonical_name, sport_id, first_snapshot_id, last_snapshot_id, same_name_federation_ids, "
                "comparability, note FROM core.federation WHERE revision_id = :r"
            ),
            p,
        ).mappings()
    }
    snaps = [
        _snapshot(r)
        for r in conn.execute(
            text(
                "SELECT snapshot_id, kind, label, precision, sort_date, period_start, period_end, seq, row_count, duplicate_of, "
                "source_published_at, resource_id FROM core.snapshot WHERE revision_id = :r ORDER BY kind, seq"
            ),
            p,
        ).mappings()
    ]
    dims = Dimensions(
        districts,
        municipalities,
        sports,
        federations,
        [s for s in snaps if s.kind == "active"],
        [s for s in snaps if s.kind == "deleted"],
    )
    with _DIM_LOCK:
        if len(_DIM_CACHE) > 16:
            _DIM_CACHE.clear()
        _DIM_CACHE[rev.revision_id] = dims
    return dims


def resolve_snapshot(dims: Dimensions, label: str | None, param: str = "snapshot") -> Snapshot:
    """Missing -> newest main-register version of the revision. Unknown label -> 404 with the nearest ones."""
    if not dims.active:
        raise ApiError(503, "no_published_data", "The revision holds no version of the main register.")
    if label is None or label == "":
        return dims.latest
    snap = dims.by_label.get(label)
    if snap is None:
        nearest = sorted(dims.active, key=lambda s: (abs(_label_ord(s.label) - _label_ord(label)), s.seq))[:3]
        raise ApiError(
            404,
            "unknown_snapshot",
            "There is no version of the main register with this label.",
            {"parameter": param, "nearest": [s.label for s in sorted(nearest, key=lambda s: s.seq)]},
        )
    return snap


def _label_ord(label: str) -> int:
    """Rough ordinal of a label (days) used only to suggest the nearest existing versions."""
    digits = [int(x) for x in label.split("-") if x.isdigit()]
    while len(digits) < 3:
        digits.append(15 if len(digits) == 2 else 6)
    y, m, d = digits[:3]
    return y * 372 + m * 31 + d


def resolve_pair(dims: Dimensions, a: str | None, b: str | None) -> tuple[Snapshot, Snapshot]:
    if not a or not b:
        raise invalid("a" if not a else "b", "Both versions a and b are required.")
    sa, sb = resolve_snapshot(dims, a, "a"), resolve_snapshot(dims, b, "b")
    if sa.seq >= sb.seq:
        raise invalid("a", "Version a must precede version b.", a=sa.label, b=sb.label)
    return sa, sb


def clear_dimension_cache() -> None:
    with _DIM_LOCK:
        _DIM_CACHE.clear()
