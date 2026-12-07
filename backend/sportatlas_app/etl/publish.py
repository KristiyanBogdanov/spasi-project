"""Atomic publication of a verified bundle and revision housekeeping."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, Engine, text

from ..db.tables import BUNDLE_TABLES, REVISION_DATA_TABLES
from .runtime import EtlError, say, utc_now

KEEP_EMPTY_STRING = {("core.source_resource", "sha256"), ("core.sport_category", "prefixes")}


@dataclass
class PublishResult:
    revision_id: str
    status: str  # published | already_current | republished
    withdrawn: list[str]


def set_state(conn: Connection, key: str, value) -> None:
    conn.execute(
        text(
            "INSERT INTO ops.app_state (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"
        ),
        {"k": key, "v": json.dumps(value)},
    )


def get_state(conn: Connection, key: str, default=None):
    row = conn.execute(text("SELECT value FROM ops.app_state WHERE key = :k"), {"k": key}).first()
    return row[0] if row else default


def current_revision(conn: Connection) -> dict | None:
    row = (
        conn.execute(
            text(
                "SELECT revision_id, content_hash, latest_active_label, degraded, data_mode, published_at "
                "FROM core.revision WHERE is_current"
            )
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def _copy_table(conn: Connection, revision_id: str, path: Path, table: str, columns: list[str]) -> int:
    """Load one bundle file with COPY. Table and column names come from the fixed allowlist."""
    cur = conn.connection.driver_connection.cursor()  # type: ignore[union-attr]
    column_sql = ", ".join(["revision_id", *columns])
    n = 0
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        if header != columns:
            raise EtlError("bundle_columns", f"{path.name}: unexpected header")
        keep = [(table, c) in KEEP_EMPTY_STRING for c in columns]
        with cur.copy(f"COPY {table} ({column_sql}) FROM STDIN") as copy:  # noqa: S608 - allowlisted identifiers
            for row in reader:
                copy.write_row([revision_id, *[(v if (v != "" or k) else None) for v, k in zip(row, keep)]])
                n += 1
    return n


def _delete_revision_data(conn: Connection, revision_id: str) -> None:
    for table in REVISION_DATA_TABLES:
        conn.execute(text(f"DELETE FROM {table} WHERE revision_id = :r"), {"r": revision_id})  # noqa: S608


def prune_revisions(conn: Connection, keep: int) -> list[str]:
    """Keep the newest ``keep`` revisions; older ones are withdrawn (row kept, data removed)."""
    rows = (
        conn.execute(
            text(
                "SELECT revision_id FROM core.revision WHERE status <> 'withdrawn' "
                "ORDER BY is_current DESC, published_at DESC NULLS LAST, created_at DESC"
            )
        )
        .scalars()
        .all()
    )
    withdrawn = []
    for revision_id in rows[keep:]:
        _delete_revision_data(conn, revision_id)
        conn.execute(
            text("UPDATE core.revision SET status = 'withdrawn', is_current = false WHERE revision_id = :r"), {"r": revision_id}
        )
        withdrawn.append(revision_id)
    return withdrawn


def publish_bundle(
    engine: Engine, bundle_dir: Path, retention: int, force: bool = False, fail_after_load: bool = False, log_tag: str = "publish"
) -> PublishResult:
    """Load every file in ONE transaction and switch the current revision. Any error rolls back."""
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    revision_id = manifest["revision_id"]
    with engine.begin() as conn:
        existing = (
            conn.execute(
                text("SELECT status, content_hash, is_current FROM core.revision WHERE revision_id = :r"), {"r": revision_id}
            )
            .mappings()
            .first()
        )
        status = "published"
        if existing and existing["status"] != "withdrawn":
            if existing["content_hash"] == manifest["content_hash"] and not force:
                if not existing["is_current"]:
                    conn.execute(text("UPDATE core.revision SET is_current = false, status = 'superseded' WHERE is_current"))
                    conn.execute(
                        text(
                            "UPDATE core.revision SET is_current = true, status = 'published', published_at = now() "
                            "WHERE revision_id = :r"
                        ),
                        {"r": revision_id},
                    )
                    set_state(conn, "last_successful_publish_at", utc_now())
                    set_state(conn, "latest_snapshot_label", manifest["latest_active_label"])
                    say(log_tag, f"revision {revision_id} was already loaded; made current again")
                    return PublishResult(revision_id, "republished", [])
                say(log_tag, f"revision {revision_id} is already current; nothing to do")
                return PublishResult(revision_id, "already_current", [])
            if not force:
                raise EtlError(
                    "revision_content_conflict",
                    f"revision {revision_id} exists with different content",
                    "bump the projection version or publish with --force",
                )
        if existing:
            _delete_revision_data(conn, revision_id)
            conn.execute(text("DELETE FROM core.revision WHERE revision_id = :r"), {"r": revision_id})
            status = "republished" if existing["status"] != "withdrawn" else "published"
        conn.execute(
            text(
                "INSERT INTO core.revision (revision_id, created_at, input_manifest_hash, content_hash, rules, reference, "
                "manifest, data_mode, status, is_current, latest_active_label, degraded, warnings) VALUES "
                "(:r, CAST(:created AS timestamptz), :imh, :ch, CAST(:rules AS jsonb), CAST(:ref AS jsonb), "
                "CAST(:manifest AS jsonb), :mode, 'published', false, :latest, :degraded, CAST(:warnings AS jsonb))"
            ),
            {
                "r": revision_id,
                "created": manifest["built_at"],
                "imh": manifest["input_manifest_hash"],
                "ch": manifest["content_hash"],
                "rules": json.dumps(manifest["rules"]),
                "ref": json.dumps(manifest["reference"]),
                "manifest": json.dumps(manifest),
                "mode": manifest["data_mode"],
                "latest": manifest["latest_active_label"],
                "degraded": bool(manifest.get("degraded")),
                "warnings": json.dumps(manifest.get("warnings", [])),
            },
        )
        rows_by_file = {f["name"]: f["rows"] for f in manifest["files"]}
        for name, table, columns in BUNDLE_TABLES:
            n = _copy_table(conn, revision_id, bundle_dir / name, table, columns)
            if n != rows_by_file[name]:
                raise EtlError("bundle_row_count", f"{name}: loaded {n} rows, manifest says {rows_by_file[name]}")
        for level, fname in (("district", "geo/districts.geojson"), ("municipality", "geo/municipalities.geojson")):
            geojson = (bundle_dir / fname).read_text(encoding="utf-8")
            meta = next(g for g in manifest["geo_sources"] if g["level"] == level)
            conn.execute(
                text(
                    "INSERT INTO core.geo_asset (revision_id, level, geojson, sha256, feature_count, meta) "
                    "VALUES (:r, :l, :g, :s, :n, CAST(:m AS jsonb))"
                ),
                {
                    "r": revision_id,
                    "l": level,
                    "g": geojson,
                    "s": meta["geojson_sha256"],
                    "n": meta["feature_count"],
                    "m": json.dumps(meta),
                },
            )
        # database-level checks before the switch (constraints already validated every row)
        loaded = conn.execute(
            text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": revision_id}
        ).scalar()
        if loaded != manifest["counts"]["registration_rows"]:
            raise EtlError("publish_check_failed", "registration rows differ from the manifest")
        orphan = conn.execute(
            text(
                "SELECT count(*) FROM core.snapshot s WHERE s.revision_id = :r AND s.kind = 'active' AND s.row_count <> "
                "(SELECT count(*) FROM core.registration_fact f WHERE f.revision_id = s.revision_id AND f.snapshot_id = s.snapshot_id)"
            ),
            {"r": revision_id},
        ).scalar()
        if orphan:
            raise EtlError("publish_check_failed", f"{orphan} versions with a row count mismatch")
        if fail_after_load:  # test hook: prove that a late failure leaves the previous revision current
            raise EtlError("publish_check_failed", "simulated failure after load")
        conn.execute(text("UPDATE core.revision SET is_current = false, status = 'superseded' WHERE is_current"))
        conn.execute(
            text("UPDATE core.revision SET is_current = true, status = 'published', published_at = now() WHERE revision_id = :r"),
            {"r": revision_id},
        )
        # names of another revision never stay behind: surrogate keys are not comparable across revisions
        conn.execute(text("DELETE FROM catalog.club_name WHERE revision_id <> :r"), {"r": revision_id})
        set_state(conn, "last_successful_publish_at", utc_now())
        set_state(conn, "latest_snapshot_label", manifest["latest_active_label"])
        withdrawn = prune_revisions(conn, retention)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as auto:
        auto.exec_driver_sql("ANALYZE core.registration_fact")
        auto.exec_driver_sql("ANALYZE core.registration_event")
    say(log_tag, f"revision {revision_id} {status}" + (f"; withdrawn {len(withdrawn)} old revision(s)" if withdrawn else ""))
    return PublishResult(revision_id, status, withdrawn)


def list_revisions(conn: Connection) -> list[dict]:
    rows = (
        conn.execute(
            text(
                "SELECT revision_id, status, is_current, data_mode, degraded, latest_active_label, created_at, published_at "
                "FROM core.revision ORDER BY published_at DESC NULLS LAST, created_at DESC"
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]
