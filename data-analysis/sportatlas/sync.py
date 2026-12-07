"""Idempotent discovery/fetch logic with content-addressed history.

The transport is injectable so the whole flow is testable offline with fixtures.
Key guarantees:
  * a payload that fails validation is quarantined and never replaces the last valid version;
  * the same content is stored once per resource (re-runs create no duplicates);
  * a changed hash under the same resource ID is kept as a new content version (history preserved);
  * identical content under a different resource ID is recorded as ``duplicate_of``;
  * an incomplete/duplicated resource listing aborts the run without touching accepted data.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .common import atomic_write_bytes, atomic_write_json, sha256_bytes, utc_now_iso
from .titles import ACTIVE, parse_title
from .validation import validate_csv_payload

STATE_VERSION = 1


@dataclass
class DownloadResult:
    status: int
    content_type: str
    body: bytes
    headers: dict = field(default_factory=dict)
    error: str | None = None
    url: str = ""


class Transport(Protocol):
    def list_resources(self) -> tuple[list[dict], int | None]:
        """Return (all resource metadata dicts across pages, total reported by the API)."""

    def download(self, resource: dict) -> DownloadResult:
        """Download the original file of a resource."""


class TransportError(Exception):
    """Temporary or permanent failure talking to the source."""


def empty_state() -> dict:
    return {
        "state_version": STATE_VERSION,
        "last_checked_at": None,
        "last_successful_sync_at": None,
        "latest_snapshot_date": None,
        "resources": {},
        "runs": [],
    }


class Store:
    """File layout under ``root``::

    state/sync_state.json
    resources/<resource_id>/<sha256[:16]>.csv      accepted, immutable content versions
    quarantine/<resource_id>/<utc>_<sha256[:16]>.bin  rejected payloads (never used by analysis)
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.state_path = self.root / "state" / "sync_state.json"

    def load_state(self) -> dict:
        if self.state_path.exists():
            with open(self.state_path, encoding="utf-8") as fh:
                return json.load(fh)
        return empty_state()

    def save_state(self, state: dict) -> None:
        atomic_write_json(self.state_path, state)

    def version_path(self, resource_id: str, sha256: str) -> Path:
        return self.root / "resources" / str(resource_id) / f"{sha256[:16]}.csv"

    def accept(self, resource_id: str, sha256: str, body: bytes) -> Path:
        path = self.version_path(resource_id, sha256)
        if not path.exists():
            atomic_write_bytes(path, body)
        return path

    def quarantine(self, resource_id: str, sha256: str, body: bytes, stamp: str, meta: dict | None = None) -> Path:
        safe = stamp.replace(":", "").replace("-", "")
        qdir = self.root / "quarantine" / str(resource_id)
        existing = sorted(qdir.glob(f"*_{sha256[:16]}.bin")) if qdir.exists() else []
        if existing:  # same rejected content seen before: keep one copy
            return existing[0]
        path = qdir / f"{safe}_{sha256[:16]}.bin"
        atomic_write_bytes(path, body)
        if meta is not None:
            atomic_write_json(path.with_suffix(".json"), meta)
        return path


def check_listing(resources: list[dict], total: int | None) -> list[str]:
    """Completeness checks for a paginated listing."""
    problems = []
    ids = [str(r.get("id")) for r in resources]
    if len(set(ids)) != len(ids):
        problems.append("duplicate_resource_ids_across_pages")
    if total is not None and len(set(ids)) != int(total):
        problems.append(f"listing_incomplete:{len(set(ids))}_of_{total}")
    if any(not r.get("uri") for r in resources):
        problems.append("resource_without_uri")
    return problems


def _needs_fetch(mode: str, remote: dict, known: dict | None) -> tuple[bool, str]:
    if known is None or not known.get("versions"):
        reviewed = (known or {}).get("reviewed_exclusion")
        if reviewed and mode != "recheck" and all(
            str(remote.get(key)) == str(reviewed.get("remote_" + key)) for key in ("updated_at", "version")
        ):
            # a reviewed, known-bad payload is not downloaded again until the portal changes the resource
            return False, "reviewed_exclusion_unchanged"
        return True, "new_resource" if known is None else "no_valid_version_yet"
    if mode == "backfill":
        return False, "already_have_valid_version"
    if mode == "recheck":
        return True, "recheck_requested"
    # incremental: only when metadata indicates a change
    for key in ("updated_at", "version"):
        if str(remote.get(key)) != str(known.get("remote_" + key)):
            return True, f"metadata_changed:{key}"
    return False, "unchanged_metadata"


def run_sync(transport: Transport, store: Store, mode: str = "incremental", now: str | None = None,
             reviewed: dict[str, dict] | None = None) -> dict:
    """Run one discovery+fetch cycle. Returns a run report (also appended to the state).

    ``reviewed`` maps resource IDs to reviewed exclusions (``{"sha256", "reason_code", ...}``): a payload
    that fails validation and has exactly the reviewed hash is recorded as a known exception instead of
    a new quarantine case, so one permanently broken resource does not block the sync status forever.
    A different hash under the same ID is validated again like any other payload.
    """
    reviewed = reviewed or {}
    assert mode in ("incremental", "backfill", "recheck")
    now = now or utc_now_iso()
    state = store.load_state()
    report = {
        "started_at": now,
        "mode": mode,
        "status": "ok",
        "listing_problems": [],
        "new_resources": [],
        "new_versions": [],
        "unchanged": [],
        "skipped": [],
        "failed": [],
        "quarantined": [],
        "duplicates": [],
        "vanished": [],
        "reviewed_exclusions": [],
    }
    try:
        resources, total = transport.list_resources()
    except TransportError as exc:
        report["status"] = "source_unavailable"
        report["error"] = str(exc)
        state["last_checked_at"] = now
        state["runs"] = (state.get("runs", []) + [report])[-50:]
        store.save_state(state)
        return report

    problems = check_listing(resources, total)
    if problems:
        report["status"] = "incomplete_listing"
        report["listing_problems"] = problems
        state["last_checked_at"] = now
        state["runs"] = (state.get("runs", []) + [report])[-50:]
        store.save_state(state)
        return report

    remote_ids = {str(r["id"]) for r in resources}
    for rid, known in state["resources"].items():
        if rid not in remote_ids and not known.get("vanished_at"):
            known["vanished_at"] = now  # keep history, never delete accepted data
            report["vanished"].append(rid)

    hash_owner = {}
    for rid, known in state["resources"].items():
        for v in known.get("versions", []):
            hash_owner.setdefault(v["sha256"], rid)

    for remote in sorted(resources, key=lambda r: int(r["id"])):
        rid = str(remote["id"])
        info = parse_title(remote.get("name", ""))
        known = state["resources"].get(rid)
        fetch, reason = _needs_fetch(mode, remote, known)
        if known is None:
            known = {"uri": remote["uri"], "versions": [], "first_seen_at": now, "last_error": None}
            state["resources"][rid] = known
            report["new_resources"].append(rid)
        known.update(
            {
                "title": remote.get("name"),
                "resource_type": info.resource_type,
                "snapshot_label": info.snapshot_label,
                "last_seen_in_listing_at": now,
                "vanished_at": None,
            }
        )
        if not fetch:
            report["skipped"].append({"resource_id": rid, "reason": reason})
            continue

        try:
            result = transport.download(remote)
        except TransportError as exc:
            known["last_error"] = {"at": now, "error": f"transport:{exc}"}
            report["failed"].append({"resource_id": rid, "error": str(exc)})
            store.save_state(state)
            continue

        digest = sha256_bytes(result.body)
        prev_rows = None
        if info.resource_type == ACTIVE and known["versions"]:
            prev_rows = known["versions"][-1].get("n_rows")
        check = validate_csv_payload(
            result.body, info.resource_type, result.status, result.content_type, previous_rows=prev_rows
        )
        if not check.ok:
            meta = {
                "retrieved_at": now,
                "http_status": result.status,
                "content_type": result.content_type,
                "headers": result.headers,
                "url": result.url,
                "errors": check.errors,
            }
            qpath = store.quarantine(rid, digest, result.body, now, meta) if result.body else None
            known["last_error"] = {"at": now, "error": ";".join(check.errors), "sha256": digest}
            if reviewed.get(rid, {}).get("sha256") == digest:
                known["reviewed_exclusion"] = {
                    "sha256": digest,
                    "reason_code": reviewed[rid].get("reason_code"),
                    "confirmed_at": now,
                    "remote_updated_at": remote.get("updated_at"),
                    "remote_version": remote.get("version"),
                }
                report["reviewed_exclusions"].append({"resource_id": rid, "sha256": digest})
                store.save_state(state)
                continue
            known.pop("reviewed_exclusion", None)
            report["quarantined"].append(
                {"resource_id": rid, "errors": check.errors, "path": str(qpath) if qpath else None}
            )
            store.save_state(state)
            continue

        # Valid payload: remember remote metadata only now, so a failed attempt is retried next time.
        known["remote_updated_at"] = remote.get("updated_at")
        known["remote_version"] = remote.get("version")
        known["last_error"] = None
        known.pop("reviewed_exclusion", None)
        if any(v["sha256"] == digest for v in known["versions"]):
            for v in known["versions"]:
                if v["sha256"] == digest:
                    v["last_verified_at"] = now
            report["unchanged"].append(rid)
            continue
        store.accept(rid, digest, result.body)
        version = {
            "sha256": digest,
            "bytes": len(result.body),
            "n_rows": check.n_rows,
            "n_cols": check.n_cols,
            "encoding": check.encoding,
            "has_bom": check.has_bom,
            "retrieved_at": result.headers.get("X-Retrieved-At", now),
            "last_verified_at": now,
            "extra_bom_in_header": check.extra_bom_in_header,
            "http_status": result.status,
            "content_type": result.content_type,
            "last_modified_header": result.headers.get("Last-Modified"),
            "download_url": result.url,
            "duplicate_of": hash_owner.get(digest) if hash_owner.get(digest) != rid else None,
        }
        if version["duplicate_of"]:
            report["duplicates"].append({"resource_id": rid, "duplicate_of": version["duplicate_of"]})
        hash_owner.setdefault(digest, rid)
        known["versions"].append(version)
        report["new_versions"].append({"resource_id": rid, "sha256": digest, "n_rows": check.n_rows})
        # checkpoint: an interrupted run keeps every file it already accepted (resumable backfill)
        store.save_state(state)

    state["last_checked_at"] = now
    if not report["failed"] and not report["quarantined"]:
        state["last_successful_sync_at"] = now
    else:
        report["status"] = "partial"
    labels = [
        r.get("snapshot_label")
        for r in state["resources"].values()
        if r.get("versions") and r.get("snapshot_label")
    ]
    state["latest_snapshot_date"] = max(labels) if labels else None
    state["runs"] = (state.get("runs", []) + [report])[-50:]
    store.save_state(state)
    return report


class QuarantineReplayTransport:
    """Re-submits quarantined payloads after validation rules were reviewed/updated (no network).

    Models the 'human review -> release' step: the listing comes from the cached discovery and the
    bodies from the quarantine directory, so the source is not contacted again.
    """

    def __init__(self, store: Store, resources: list[dict], total: int | None):
        self.store, self.resources, self.total = store, resources, total

    def list_resources(self):
        return list(self.resources), self.total

    def download(self, resource: dict) -> DownloadResult:
        qdir = self.store.root / "quarantine" / str(resource["id"])
        candidates = sorted(qdir.glob("*.bin")) if qdir.exists() else []
        if not candidates:
            raise TransportError("no quarantined payload to replay")
        path = candidates[-1]
        meta_path = path.with_suffix(".json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        stamp = path.name.split("_")[0]  # e.g. 20261207T152609Z
        retrieved = meta.get("retrieved_at") or (
            f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}Z"
        )
        headers = dict(meta.get("headers", {}))
        headers["X-Retrieved-At"] = retrieved
        return DownloadResult(
            status=meta.get("http_status", 200),
            content_type=meta.get("content_type", ""),
            body=path.read_bytes(),
            headers=headers,
            url=meta.get("url", ""),
        )
