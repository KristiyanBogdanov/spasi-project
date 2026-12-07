"""Versions, coverage, provenance and synchronisation status (FR-M01..M04, SY-05)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from ..methodology import load_methodology
from .context import Dimensions, Revision, Snapshot
from .history import gap_intervals, missing_months
from .metrics import rows

RETROSPECTIVE_DAYS = 62  # a version published much later than the period it describes


def _iso(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


def _snapshot_row(s: Snapshot, by_id: dict[str, Snapshot]) -> dict[str, Any]:
    retro = None
    if s.source_published_at is not None:
        retro = (s.source_published_at.date() - s.period_end).days > RETROSPECTIVE_DAYS
    dup = by_id.get(s.duplicate_of) if s.duplicate_of else None
    return {
        **s.public(),
        "period_start": s.period_start.isoformat(),
        "period_end": s.period_end.isoformat(),
        "source_published_at": _iso(s.source_published_at),
        "row_count": s.row_count,
        "duplicate_of_label": dup.label if dup else None,
        "published_retrospectively": retro,
        "resource_id": s.resource_id,
    }


def snapshots(conn: Connection, rev: Revision, dims: Dimensions) -> dict[str, Any]:
    by_id = {s.snapshot_id: s for s in dims.active + dims.deleted}
    months_active = {s.label[:7] for s in dims.active}
    months_deleted = {s.label[:7] for s in dims.deleted}
    all_snaps = sorted(dims.active + dims.deleted, key=lambda s: s.sort_date)
    calendar = []
    if all_snaps:
        y, m = (int(x) for x in all_snaps[0].label[:7].split("-"))
        last = all_snaps[-1].label[:7]
        while f"{y:04d}-{m:02d}" <= last:
            key = f"{y:04d}-{m:02d}"
            calendar.append({"month": key, "has_active": key in months_active, "has_deleted": key in months_deleted})
            m += 1
            if m == 13:
                y, m = y + 1, 1
    resources = rows(
        conn,
        "SELECT resource_id, kind, title, validation_status, reason_code, source_created_at, retrieved_at, "
        "content_version, is_latest_content, duplicate_of_resource_id FROM core.source_resource "
        "WHERE revision_id = :rev ORDER BY resource_id::bigint, content_version",
        {"rev": rev.revision_id},
    )
    excluded = [
        {
            "resource_id": r["resource_id"],
            "kind": r["kind"],
            "title": r["title"],
            "validation_status": r["validation_status"],
            "reason_code": r["reason_code"],
            "source_created_at": _iso(r["source_created_at"]),
        }
        for r in resources
        if r["validation_status"] != "accepted"
    ]
    counts: dict[str, int] = {}
    for r in resources:
        if r["is_latest_content"]:
            counts[r["validation_status"]] = counts.get(r["validation_status"], 0) + 1
    return {
        "active": [_snapshot_row(s, by_id) for s in dims.active],
        "deleted": [_snapshot_row(s, by_id) for s in dims.deleted],
        "calendar": calendar,
        "gap_intervals": gap_intervals(dims.active),
        "missing_months": missing_months(dims.active),
        "excluded_resources": excluded,
        "resource_counts": counts,
        "gap_break_days": int(load_methodology()["gap_break_days"]),
    }


def metadata(rev: Revision, operator_contact: str, app_version: str) -> dict[str, Any]:
    m = rev.manifest
    meth = load_methodology()
    return {
        "source": m.get("source", {}),
        "unofficial": True,
        "revision": {
            "id": rev.revision_id,
            "is_current": rev.is_current,
            "published_at": _iso(rev.published_at),
            "built_at": m.get("built_at"),
            "data_mode": rev.data_mode,
            "degraded": rev.degraded,
            "latest_snapshot_label": rev.latest_active_label,
            "input_manifest_hash": m.get("input_manifest_hash"),
            "content_hash": m.get("content_hash"),
            "code": m.get("code", {}),
        },
        "rules": m.get("rules", {}),
        "reference": {
            "ekatte": m.get("reference", {}).get("ekatte", {}),
            "boundaries": m.get("reference", {}).get("boundaries", {}),
            "geo_sources": [
                {
                    k: g.get(k)
                    for k in (
                        "level",
                        "url",
                        "file",
                        "layer",
                        "reference_date",
                        "boundaries_version",
                        "retrieved_at",
                        "archive_sha256",
                        "source_crs",
                        "target_crs",
                        "transform_version",
                        "simplification",
                        "tolerance_m",
                        "coordinate_decimals",
                        "feature_count",
                        "attribution",
                        "legal_note",
                    )
                }
                for g in m.get("geo_sources", [])
            ],
        },
        "counts": m.get("counts", {}),
        "methodology": {
            "version": meth["version"],
            "gap_break_days": meth["gap_break_days"],
            "initial_fill": meth["initial_fill"],
            "unknown_municipality_max_share": meth["unknown_municipality_max_share"],
            "top_n": meth["top_n"],
        },
        "operator_contact": operator_contact or None,
        "app_version": app_version,
    }


def app_state(conn: Connection) -> dict[str, Any]:
    return {r["key"]: r["value"] for r in rows(conn, "SELECT key, value FROM ops.app_state", {})}


def status(conn: Connection, scheduler_enabled: bool, catalog_enabled: bool) -> dict[str, Any]:
    """Three separate moments are kept apart: last check, last successful publication, date of the data."""
    state = app_state(conn)
    cur = (
        conn.execute(
            text(
                "SELECT revision_id, degraded, data_mode, published_at, latest_active_label, warnings "
                "FROM core.revision WHERE is_current"
            )
        )
        .mappings()
        .first()
    )
    runs = rows(
        conn,
        "SELECT run_id, kind, mode, started_at, finished_at, status, counts, reason_codes, steps, revision_id "
        "FROM ops.sync_run ORDER BY run_id DESC LIMIT 10",
        {},
    )
    last = runs[0] if runs else None
    boot = state.get("bootstrap") or {}
    if cur is None:
        overall = "error" if boot.get("state") == "failed" else "bootstrapping"
    elif last is not None and last["status"] == "error":
        overall = "error"
    elif cur["degraded"] or (last is not None and last["status"] == "degraded"):
        overall = "degraded"
    else:
        overall = "ok"
    resource_counts: dict[str, int] = {}
    problem_resources: list[dict[str, Any]] = []
    if cur is not None:
        for r in rows(
            conn,
            "SELECT resource_id, kind, validation_status, reason_code FROM core.source_resource "
            "WHERE revision_id = :rev AND is_latest_content ORDER BY resource_id::bigint",
            {"rev": cur["revision_id"]},
        ):
            resource_counts[r["validation_status"]] = resource_counts.get(r["validation_status"], 0) + 1
            if r["validation_status"] != "accepted":
                problem_resources.append(r)
    return {
        "status": overall,
        "scheduler": "enabled" if scheduler_enabled else "disabled",
        "catalog": "enabled" if catalog_enabled else "disabled",
        "current_revision": cur["revision_id"] if cur else None,
        "data_mode": cur["data_mode"] if cur else None,
        "degraded": bool(cur["degraded"]) if cur else False,
        "last_checked_at": state.get("last_checked_at"),
        "last_successful_publish_at": state.get("last_successful_publish_at"),
        "latest_snapshot_label": state.get("latest_snapshot_label") or (cur["latest_active_label"] if cur else None),
        "resource_counts": resource_counts,
        "problem_resources": problem_resources,
        "missing_resources": boot.get("missing") or [],
        "warnings": list(cur["warnings"] or []) if cur else [],
        "bootstrap": {
            k: boot.get(k)
            for k in (
                "state",
                "step",
                "step_no",
                "steps_total",
                "message",
                "progress",
                "completed_at",
                "updated_at",
                "error_code",
                "duration_s",
            )
        },
        "runs": [
            {
                "run_id": r["run_id"],
                "kind": r["kind"],
                "mode": r["mode"],
                "status": r["status"],
                "started_at": _iso(r["started_at"]),
                "finished_at": _iso(r["finished_at"]),
                "counts": r["counts"],
                "reason_codes": list(r["reason_codes"] or []),
                "steps": r["steps"],
                "revision_id": r["revision_id"],
            }
            for r in runs
        ],
    }
