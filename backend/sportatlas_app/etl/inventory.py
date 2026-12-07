"""Resource inventory: which portal resources exist, their status and which ones feed a revision.

Works on the files written by ``sportatlas.sync`` (``sync_state.json``) and by the discovery step
(``discovery.json``). Nothing here touches the network.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Settings
from ..methodology import load_methodology
from .runtime import read_json, write_json_atomic

TRANSIENT_ERRORS = ("html_instead_of_csv", "http_status_", "empty_body", "transport")
KIND = {"active_snapshot": "active", "deleted_snapshot": "deleted", "other": "other", "unknown": "unknown"}


def load_reviewed() -> dict[str, dict]:
    """Reviewed exclusions from ``config/reviewed_exclusions.json`` keyed by resource ID."""
    from sportatlas.common import CONFIG_DIR

    data = read_json(Path(CONFIG_DIR) / "reviewed_exclusions.json", {"exclusions": []})
    return {str(e["resource_id"]): e for e in data.get("exclusions", [])}


def reason_code(error: str) -> str:
    """First error code without its detail (details may carry header names; codes are safe to show)."""
    first = (error or "").split(";")[0]
    code = first.split(":")[0]
    if code.startswith("http_status_"):
        return code
    return code or "unknown_error"


def is_transient(error: str) -> bool:
    return any((error or "").startswith(t) for t in TRANSIENT_ERRORS)


def reconcile_reviewed(settings: Settings, reviewed: dict[str, dict]) -> list[str]:
    """Apply the reviewed-exclusion list to payloads that are already in the quarantine.

    This is the normal review flow: a payload is quarantined, a person reviews it and adds its hash to
    the list; the next run recognises the quarantined payload without downloading it again.
    """
    from sportatlas.common import sha256_file
    from sportatlas.sync import Store

    store = Store(settings.egov_raw)
    if not store.state_path.exists():
        return []
    state = store.load_state()
    discovery = read_json(settings.egov_raw / "state" / "discovery.json", {"resources": []})
    listing = {str(r["id"]): r for r in discovery.get("resources", [])}
    changed: list[str] = []
    for rid, known in state["resources"].items():
        entry = reviewed.get(rid)
        current = known.get("reviewed_exclusion")
        if current and (entry is None or entry["sha256"] != current.get("sha256")):
            known.pop("reviewed_exclusion")  # the review was withdrawn or points at another payload
            changed.append(rid)
            current = None
        if entry is None or current or known.get("versions"):
            continue
        qdir = settings.egov_raw / "quarantine" / rid
        hits = sorted(qdir.glob(f"*_{entry['sha256'][:16]}.bin")) if qdir.exists() else []
        if not hits or sha256_file(hits[0]) != entry["sha256"]:
            continue
        meta = read_json(hits[0].with_suffix(".json"), {})
        remote = listing.get(rid, {})
        retrieved = meta.get("retrieved_at") or ""
        updated = str(remote.get("updated_at") or "")
        # remember the portal metadata only when the payload was fetched after the last portal update
        fresh = bool(retrieved) and bool(updated) and updated.replace(" ", "T") <= retrieved
        known["reviewed_exclusion"] = {
            "sha256": entry["sha256"],
            "reason_code": entry.get("reason_code"),
            "confirmed_at": retrieved or None,
            "remote_updated_at": remote.get("updated_at") if fresh else None,
            "remote_version": remote.get("version") if fresh else None,
        }
        changed.append(rid)
    if changed:
        store.save_state(state)
    return changed


@dataclass
class InputSelection:
    """The exact content versions that feed one build, plus the status of every known resource."""

    pin: list[dict]  # [{resource_id, sha256, snapshot_id}]
    resources: list[dict]  # rows of source_resource.csv
    warnings: list[dict] = field(default_factory=list)
    pending: list[dict] = field(default_factory=list)
    quarantined: list[dict] = field(default_factory=list)

    @property
    def input_manifest_hash(self) -> str:
        payload = sorted((p["snapshot_id"], p["resource_id"], p["sha256"]) for p in self.pin)
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()

    @property
    def status_hash(self) -> str:
        payload = sorted(
            (r["resource_id"], r["sha256"], r["validation_status"], r["reason_code"] or "")
            for r in self.resources
            if r["validation_status"] != "accepted"
        )
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()

    @property
    def degraded(self) -> bool:
        return bool(self.pending or self.quarantined)

    def write_pin(self, path: Path) -> None:
        write_json_atomic(path, {"resources": [{"resource_id": p["resource_id"], "sha256": p["sha256"]} for p in self.pin]})


def _portal_time(value: str | None) -> str:
    """Portal timestamps carry no zone; they are interpreted as Europe/Sofia local time."""
    if not value:
        return ""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    try:
        local = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("Europe/Sofia"))
    except ValueError:
        return ""
    return local.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def select_inputs(
    settings: Settings, reviewed: dict[str, dict], pin_override: dict[str, str | None] | None = None
) -> InputSelection:
    """Decide which accepted content versions are used and describe every resource.

    ``pin_override`` (resource_id -> sha256 or None) restricts the build to an exact historical set
    (used by the baseline verification); resources outside it are ignored.
    """
    from sportatlas.titles import ACTIVE, DELETED, parse_title

    from .runtime import source_config

    cfg = source_config(settings)
    discovery = read_json(settings.egov_raw / "state" / "discovery.json", {"resources": []})
    state = read_json(settings.egov_raw / "state" / "sync_state.json", {"resources": {}})
    license_ref = (discovery.get("terms_of_use") or {}).get("name", "") or ""
    drop_ratio = float(load_methodology()["row_drop_exclude_ratio"])
    rows: list[dict] = []
    candidates: list[dict] = []
    warnings: list[dict] = []
    pending: list[dict] = []
    quarantined: list[dict] = []

    for res in sorted(discovery.get("resources", []), key=lambda r: int(r["id"])):
        rid = str(res["id"])
        if pin_override is not None and rid not in pin_override:
            continue
        known = state["resources"].get(rid, {})
        info = parse_title(res.get("name", ""))
        base = {
            "resource_id": rid,
            "kind": KIND.get(info.resource_type, "unknown"),
            "title": res.get("name", "") or "",
            "source_url": cfg["egov"]["download_url_template"].format(uri=res["uri"]),
            "source_created_at": _portal_time(res.get("created_at")),
            "source_updated_at": _portal_time(res.get("updated_at")),
            "license_ref": license_ref,
        }
        vanished = bool(known.get("vanished_at")) or bool(res.get("vanished"))
        versions = known.get("versions", [])
        if pin_override is not None:
            versions = [v for v in versions if v["sha256"] == pin_override[rid]]
        if not versions:
            err = (known.get("last_error") or {}).get("error", "")
            rev = known.get("reviewed_exclusion")
            if rev and pin_override is None or (pin_override is not None and rid in reviewed):
                entry = rev or reviewed[rid]
                status, code, sha = "reviewed_exclusion", entry.get("reason_code") or "reviewed", entry["sha256"]
            elif vanished:
                status, code, sha = "missing", "vanished_from_listing", ""
            elif err and not is_transient(err):
                status, code, sha = "quarantined", reason_code(err), (known.get("last_error") or {}).get("sha256") or ""
                quarantined.append({"resource_id": rid, "reason_code": code})
            else:
                status, code, sha = "pending", reason_code(err) if err else "not_downloaded", ""
                pending.append({"resource_id": rid, "reason_code": code})
            rows.append(
                {
                    **base,
                    "retrieved_at": (known.get("last_error") or {}).get("at") or "",
                    "sha256": sha,
                    "size_bytes": "",
                    "content_version": 0,
                    "is_latest_content": True,
                    "validation_status": status,
                    "reason_code": code,
                    "duplicate_of_resource_id": "",
                }
            )
            continue
        for n, v in enumerate(versions, start=1):
            latest = n == len(versions)
            row = {
                **base,
                "retrieved_at": v.get("retrieved_at") or "",
                "sha256": v["sha256"],
                "size_bytes": v.get("bytes", ""),
                "content_version": n,
                "is_latest_content": latest,
                "validation_status": "missing" if vanished else "accepted",
                "reason_code": "vanished_from_listing" if vanished else "",
                "duplicate_of_resource_id": v.get("duplicate_of") or "",
            }
            rows.append(row)
            if latest:
                candidates.append({"row": row, "info": info, "n_rows": v.get("n_rows") or 0})
        if vanished:
            warnings.append({"code": "resource_missing_from_listing", "detail": rid})

    def exclude(cand: dict, code: str) -> None:
        cand["row"]["validation_status"] = "quarantined"
        cand["row"]["reason_code"] = code
        quarantined.append({"resource_id": cand["row"]["resource_id"], "reason_code": code})

    usable: list[dict] = []
    for cand in candidates:
        info = cand["info"]
        if info.resource_type not in (ACTIVE, DELETED) or not info.snapshot_label:
            exclude(cand, "unrecognized_title" if info.resource_type not in (ACTIVE, DELETED) else "no_date_in_title")
            continue
        usable.append(cand)
    # one resource per (type, label): identical bytes are a duplicate upload; different bytes under the
    # same title are resolved to the newest resource and reported for review
    by_label: dict[tuple[str, str], list[dict]] = {}
    for cand in usable:
        by_label.setdefault((cand["info"].resource_type, cand["info"].snapshot_label), []).append(cand)
    chosen: list[dict] = []
    for (_rtype, label), group in sorted(by_label.items()):
        group.sort(key=lambda c: int(c["row"]["resource_id"]))
        if len(group) > 1:
            hashes = {c["row"]["sha256"] for c in group}
            keep = group[0] if len(hashes) == 1 else group[-1]
            for other in group:
                if other is keep:
                    continue
                if len(hashes) == 1:
                    other["row"]["duplicate_of_resource_id"] = keep["row"]["resource_id"]
                    other["row"]["reason_code"] = "duplicate_content_same_label"
                else:
                    exclude(other, "superseded_same_label")
            warnings.append(
                {"code": "duplicate_label" if len(hashes) == 1 else "conflicting_label_resolved_newest", "detail": label}
            )
            chosen.append(keep)
        else:
            chosen.append(group[0])
    # abrupt row drop against the previous chronological version of the main register (SY-03)
    active = sorted(
        (c for c in chosen if c["info"].resource_type == ACTIVE), key=lambda c: (c["info"].sort_date, c["info"].snapshot_label)
    )
    prev_rows = None
    final: list[dict] = []
    for cand in active:
        if prev_rows and cand["n_rows"] < prev_rows * (1 - drop_ratio):
            exclude(cand, "row_drop_vs_previous_snapshot")
            continue
        prev_rows = cand["n_rows"]
        final.append(cand)
    final += [c for c in chosen if c["info"].resource_type == DELETED]
    pin = [
        {
            "resource_id": c["row"]["resource_id"],
            "sha256": c["row"]["sha256"],
            "snapshot_id": ("A_" if c["info"].resource_type == ACTIVE else "D_") + c["info"].snapshot_label,
        }
        for c in final
    ]
    rows.sort(key=lambda r: (int(r["resource_id"]), r["content_version"], r["sha256"]))
    return InputSelection(pin=pin, resources=rows, warnings=warnings, pending=pending, quarantined=quarantined)
