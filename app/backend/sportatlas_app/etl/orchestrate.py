"""Bootstrap, daily check and rebuilds (spec §4.1, §7).

Downloads go to <data>/work/egov (the analysis package's Store layout) and are deleted after a successful
publish; the database keeps the allowlisted rows needed for every later rebuild.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd
from sportatlas.common import atomic_write_json, utc_now_iso
from sportatlas.portal import EgovTransport, PoliteSession
from sportatlas.sync import Store, TransportError, run_sync
from sportatlas.titles import ACTIVE, DELETED, parse_title

from .. import db, logs
from ..config import Settings, reviewed_exclusions, sources_config
from . import build as B
from .parse import DELETION_COLUMNS, MAIN_COLUMNS, parse_deletions, parse_main
from .reference import ensure_geometry, ensure_reference_files, load_reference

log = logs.get("sync")
KIND = {ACTIVE: "main", DELETED: "deletion"}


class CountingTransport:
    """Wraps a transport to report download progress (spec §7.5)."""

    def __init__(self, inner, runtime=None, store: Store | None = None):
        self.inner, self.runtime, self.store = inner, runtime, store
        self.done = 0
        self.total = 0
        self.listed = 0

    def dataset_details(self):
        return self.inner.dataset_details()

    def terms_of_use(self, terms_id):
        return self.inner.terms_of_use(terms_id)

    def list_resources(self):
        resources, total = self.inner.list_resources()
        self.listed = len(resources)
        state = self.store.load_state() if self.store else {"resources": {}}
        known = state["resources"]
        self.total = sum(1 for r in resources if not known.get(str(r["id"]), {}).get("versions")
                         and not known.get(str(r["id"]), {}).get("reviewed_exclusion"))
        if self.runtime is not None:
            self.runtime.set_progress("download", 0, self.total)
        log.info("[sync] listing ok: %d resources (%d to download)", len(resources), self.total)
        return resources, total

    def download(self, resource):
        result = self.inner.download(resource)
        self.done += 1
        if self.runtime is not None:
            self.runtime.set_progress("download", min(self.done, max(self.total, self.done)), max(self.total, self.done))
        return result


# ---------- stored inputs ----------

def load_stored(path: Path):
    """Read everything needed for a rebuild from a database file."""
    conn = db.connect_ro(path)
    try:
        meta = db.get_meta(conn)
        mains = []
        for v in conn.execute("SELECT * FROM versions ORDER BY as_of"):
            rows = pd.read_sql_query(
                """SELECT row_no, registration_no, regno_valid, prefix, club_name, sport_raw, federation_raw, seat_raw,
                          municipality_raw, district_raw, registration_date FROM club_rows WHERE version_id = ? ORDER BY row_no""",
                conn, params=(v["id"],))
            rows["registration_no"] = rows["registration_no"].fillna("")
            rows["regno_valid"] = rows["regno_valid"].astype(bool)
            rows["prefix"] = rows["prefix"].where(rows["regno_valid"], None)
            mains.append(B.MainVersion(v["label"], v["precision"], date.fromisoformat(v["as_of"]), v["resource_id"],
                                       v["sha256"], v["retrieved_at"], v["legal_entities"], rows[MAIN_COLUMNS]))
        deletions = []
        for d in conn.execute("SELECT * FROM deletion_lists ORDER BY as_of"):
            rows = pd.read_sql_query(
                """SELECT row_no, registration_no, club_name, stated_deletion_date, reason_category, sport_raw, seat_raw
                   FROM deletion_rows WHERE list_label = ? ORDER BY row_no""", conn, params=(d["label"],))
            deletions.append(B.DeletionList(d["label"], date.fromisoformat(d["as_of"]), d["resource_id"], d["sha256"],
                                            d["retrieved_at"], rows[DELETION_COLUMNS]))
        sync_state = [dict(r) for r in conn.execute("SELECT * FROM sync_state")]
        sync_runs = [dict(r) for r in conn.execute("SELECT * FROM sync_runs ORDER BY id")]
        return mains, deletions, meta, sync_state, sync_runs
    finally:
        conn.close()


def _state_rows_from_store(state: dict) -> list[dict]:
    out = []
    for rid, r in state["resources"].items():
        info_kind = KIND.get(r.get("resource_type"), "other")
        versions = r.get("versions") or []
        if r.get("vanished_at"):
            status = "missing"
        elif versions:
            status = "accepted"
        elif r.get("reviewed_exclusion"):
            status = "excluded"
        elif r.get("last_error"):
            status = "quarantined"
        else:
            status = "pending"
        latest = versions[-1] if versions else {}
        rex = r.get("reviewed_exclusion") or {}
        out.append({
            "resource_id": rid, "kind": info_kind, "label": r.get("snapshot_label"),
            "sha256": latest.get("sha256") or rex.get("sha256") or (r.get("last_error") or {}).get("sha256") or "",
            "retrieved_at": latest.get("retrieved_at") or rex.get("confirmed_at") or "",
            "status": status, "uri": r.get("uri"),
            "remote_updated_at": r.get("remote_updated_at") or rex.get("remote_updated_at"),
            "remote_version": r.get("remote_version") or rex.get("remote_version"),
            "n_rows": latest.get("n_rows"),
        })
    return out


def _store_state_from_rows(rows: list[dict]) -> dict:
    """Seed the analysis Store state from the sync_state table (daily check)."""
    resources = {}
    for s in rows:
        rtype = {"main": ACTIVE, "deletion": DELETED}.get(s["kind"], "other")
        known = {"uri": s.get("uri"), "versions": [], "first_seen_at": s.get("retrieved_at"), "last_error": None,
                 "resource_type": rtype, "snapshot_label": s.get("label"), "vanished_at": None,
                 "remote_updated_at": s.get("remote_updated_at"), "remote_version": s.get("remote_version")}
        if s["status"] in ("accepted", "missing") and s.get("sha256"):
            known["versions"] = [{"sha256": s["sha256"], "n_rows": s.get("n_rows"), "retrieved_at": s.get("retrieved_at")}]
        if s["status"] == "missing":
            known["vanished_at"] = s.get("retrieved_at")
        if s["status"] == "excluded":
            known["reviewed_exclusion"] = {"sha256": s.get("sha256"), "remote_updated_at": s.get("remote_updated_at"),
                                           "remote_version": s.get("remote_version")}
        resources[s["resource_id"]] = known
    return {"state_version": 1, "last_checked_at": None, "last_successful_sync_at": None, "latest_snapshot_date": None,
            "resources": resources, "runs": []}


def inputs_from_store(store: Store, only_new: set[tuple[str, str]] | None = None):
    """Parse accepted payloads of the store into MainVersion / DeletionList objects.

    ``only_new``: restrict to these (resource_id, sha256) pairs (daily check)."""
    state = store.load_state()
    mains: dict[str, B.MainVersion] = {}
    deletions: dict[str, B.DeletionList] = {}
    for rid in sorted(state["resources"], key=lambda x: int(x) if x.isdigit() else 0):
        r = state["resources"][rid]
        versions = r.get("versions") or []
        if not versions or r.get("resource_type") not in (ACTIVE, DELETED):
            continue
        info = parse_title(r.get("title") or "")
        label = r.get("snapshot_label") or info.snapshot_label
        if not label:
            continue
        v = versions[-1]
        if only_new is not None and (rid, v["sha256"]) not in only_new:
            continue
        path = store.version_path(rid, v["sha256"])
        if not path.exists():
            log.warning("[sync] payload of resource %s missing in work/", rid)
            continue
        body = path.read_bytes()
        precision = "month" if len(label) == 7 else "day"
        as_of = _as_of(label)
        if r["resource_type"] == ACTIVE:
            p = parse_main(body)
            if label in mains:
                log.warning("[sync] two main resources for %s; using resource %s", label, rid)
            mains[label] = B.MainVersion(label, precision, as_of, rid, v["sha256"], v.get("retrieved_at") or utc_now_iso(),
                                         p.legal_entities, p.rows)
            log.info("[sync] parsed %s (main %s): %d rows", rid, label, len(p.rows))
        else:
            rows = parse_deletions(body)
            if label in deletions:
                log.warning("[sync] two deletion resources for %s; using resource %s", label, rid)
            deletions[label] = B.DeletionList(label, as_of, rid, v["sha256"], v.get("retrieved_at") or utc_now_iso(), rows)
            log.info("[sync] parsed %s (deletions %s): %d rows", rid, label, len(rows))
        del body
    return list(mains.values()), list(deletions.values())


def _as_of(label: str) -> date:
    import calendar

    if len(label) == 7:
        y, m = int(label[:4]), int(label[5:7])
        return date(y, m, calendar.monthrange(y, m)[1])
    return date.fromisoformat(label)


# ---------- publishing ----------

def _next_run_id(runs: list[dict]) -> int:
    return (max((r["id"] for r in runs), default=0)) + 1


def publish(settings: Settings, inp: B.BuildInput, runtime=None) -> B.BuildReport:
    """Build next to the live file and swap atomically; a failed build never touches the live database."""
    progress = runtime.set_progress if runtime is not None else None
    report = B.build_database(inp, settings.db_new_path, progress)
    os.replace(settings.db_new_path, settings.db_path)
    log.info("[build] published build %s (previous kept until swap)", report.build_id)
    return report


def _record_failure_in_live(settings: Settings, run: dict) -> None:
    if not db.quick_check(settings.db_path):
        return
    conn = db.connect_rw(settings.db_path)
    try:
        conn.execute("""INSERT INTO sync_runs(started_at, finished_at, status, checked, downloaded, accepted, quarantined,
                        published, reason_code, message) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                     (run["started_at"], run.get("finished_at"), run["status"], run.get("checked"), run.get("downloaded"),
                      run.get("accepted"), run.get("quarantined"), 0, run.get("reason_code"), run.get("message")))
        db.set_meta(conn, "last_checked_at", run.get("finished_at") or run["started_at"])
        conn.commit()
    finally:
        conn.close()


def _transport(settings: Settings, runtime, store: Store):
    cfg = sources_config()
    return CountingTransport(EgovTransport(cfg), runtime, store)


def _sync_from_portal(transport, store: Store, mode: str) -> tuple[dict, str | None]:
    details = transport.dataset_details()
    terms = transport.terms_of_use(details["terms_of_use_id"])
    terms_name = (terms or {}).get("name") or None
    if terms_name:
        atomic_write_json(store.root / "state" / "terms_of_use.json", {"name": terms_name})
    report = run_sync(transport, store, mode=mode, reviewed=reviewed_exclusions())
    return report, terms_name


def _stored_terms(store: Store) -> str | None:
    p = store.root / "state" / "terms_of_use.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8")).get("name")
    return None


def _merge(stored, new, key=lambda x: x.label):
    out = {key(x): x for x in stored}
    for x in new:
        out[key(x)] = x
    return list(out.values())


def bootstrap(settings: Settings, runtime=None, offline: bool = False, transport=None, verify_pins: bool = True) -> bool:
    """First full build (spec §7.1). Resumable: payloads already accepted in work/ are not downloaded again."""
    settings.ensure_dirs()
    started = utc_now_iso()
    cfg = sources_config()
    session = None if (offline or transport is not None) else PoliteSession(cfg["http"])
    if runtime is not None:
        runtime.set_progress("reference", 0, 1)
    ensure_reference_files(settings, session, offline=offline, verify_pins=verify_pins)
    ref = load_reference(settings)
    ensure_geometry(settings, ref)
    store = Store(settings.work_dir / "egov")
    run = {"started_at": started, "status": "ok", "published": 1}
    if offline:
        terms_name = _stored_terms(store)
        state = store.load_state()
        run.update(checked=len(state["resources"]), downloaded=0)
    else:
        transport = CountingTransport(transport, runtime, store) if transport is not None else _transport(settings, runtime, store)
        try:
            report, terms_name = _sync_from_portal(transport, store, "backfill")
        except TransportError as exc:
            log.error("[bootstrap] portal not reachable: %s", exc)
            return False
        if report["status"] in ("incomplete_listing", "source_unavailable"):
            log.error("[bootstrap] %s: %s", report["status"], ";".join(report.get("listing_problems", [])))
            return False
        if report["failed"]:
            log.error("[bootstrap] %d downloads failed (e.g. resource %s); run again to resume", len(report["failed"]),
                      report["failed"][0]["resource_id"])
            return False
        for q in report["quarantined"]:
            log.warning("[sync] quarantined %s: %s", q["resource_id"], ";".join(q["errors"]))
        run.update(checked=transport.listed, downloaded=transport.done, accepted=len(report["new_versions"]),
                   quarantined=len(report["quarantined"]))
    state = store.load_state()
    mains, deletions = inputs_from_store(store)
    now = utc_now_iso()
    run["finished_at"] = now
    inp = B.BuildInput(mains, deletions, ref,
                       meta={"terms_of_use_name": terms_name, "dataset_uri": cfg["egov"]["dataset_uri"],
                             "last_checked_at": now, "last_published_at": now},
                       sync_state=_state_rows_from_store(state), sync_runs=[{**run, "id": 1}])
    try:
        publish(settings, inp, runtime)
    except B.BuildError as exc:
        log.error("[build] checks failed (%s): %s", exc.reason_code, exc)
        return False
    shutil.rmtree(settings.work_dir, ignore_errors=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    return True


def daily_check(settings: Settings, runtime=None, transport=None) -> dict:
    """One daily check (spec §7.2). Returns the run record."""
    lock = runtime.run_lock if runtime is not None else None
    if lock is not None and not lock.acquire(blocking=False):
        log.info("[sync] another run is in progress; skipped")
        return {"status": "skipped"}
    try:
        return _daily_check(settings, runtime, transport)
    finally:
        if lock is not None:
            lock.release()


def _daily_check(settings: Settings, runtime, transport) -> dict:
    started = utc_now_iso()
    cfg = sources_config()
    mains, deletions, meta, sync_state, sync_runs = load_stored(settings.db_path)
    work = settings.work_dir / "egov"
    shutil.rmtree(work, ignore_errors=True)
    store = Store(work)
    store.save_state(_store_state_from_rows(sync_state))
    transport = transport or CountingTransport(EgovTransport(cfg), None, store)
    run = {"started_at": started, "status": "ok", "published": 0}
    try:
        report, terms_name = _sync_from_portal(transport, store, "incremental")
    except TransportError as exc:
        msg = str(exc)
        if "HTTP 403" in msg:
            log.error("[sync] the portal refused the request (HTTP 403). If the server is outside Bulgaria, send its IP "
                      "address to the portal team (they offered to allow it).")
        run.update(status="failed", reason_code="source_unavailable", message=msg[:200], finished_at=utc_now_iso())
        _record_failure_in_live(settings, run)
        return run
    if report["status"] in ("incomplete_listing", "source_unavailable"):
        run.update(status="failed", reason_code="listing_incomplete" if report["status"] == "incomplete_listing"
                   else "source_unavailable", message=";".join(report.get("listing_problems", []))[:200],
                   finished_at=utc_now_iso())
        log.warning("[sync] %s; nothing changed", run["reason_code"])
        _record_failure_in_live(settings, run)
        return run
    new_pairs = {(v["resource_id"], v["sha256"]) for v in report["new_versions"]}
    run.update(checked=getattr(transport, "listed", None), downloaded=getattr(transport, "done", None),
               accepted=len(new_pairs), quarantined=len(report["quarantined"]),
               status="partial" if report["failed"] or report["quarantined"] else "ok")
    state = store.load_state()
    now = utc_now_iso()
    new_state_rows = _state_rows_from_store(state)
    if not new_pairs:
        run["finished_at"] = now
        conn = db.connect_rw(settings.db_path)
        try:
            conn.execute("DELETE FROM sync_state")
            for s in new_state_rows:
                conn.execute("""INSERT INTO sync_state(resource_id, kind, label, sha256, retrieved_at, status, uri,
                                remote_updated_at, remote_version, n_rows) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                             (s["resource_id"], s["kind"], s["label"], s["sha256"], s["retrieved_at"], s["status"], s["uri"],
                              s["remote_updated_at"], s["remote_version"], s["n_rows"]))
            conn.execute("""INSERT INTO sync_runs(started_at, finished_at, status, checked, downloaded, accepted, quarantined,
                            published, reason_code, message) VALUES (?,?,?,?,?,?,?,0,NULL,NULL)""",
                         (run["started_at"], now, run["status"], run.get("checked"), run.get("downloaded"), 0,
                          run.get("quarantined")))
            db.set_meta(conn, "last_checked_at", now)
            if terms_name:
                db.set_meta(conn, "terms_of_use_name", terms_name)
            conn.commit()
        finally:
            conn.close()
        shutil.rmtree(work, ignore_errors=True)
        log.info("[sync] nothing new")
        return run
    new_mains, new_dels = inputs_from_store(store, only_new=new_pairs)
    ref = load_reference(settings)
    run.update(finished_at=now, published=1)
    inp = B.BuildInput(_merge(mains, new_mains), _merge(deletions, new_dels), ref,
                       meta={"terms_of_use_name": terms_name or meta.get("terms_of_use_name"),
                             "dataset_uri": meta.get("dataset_uri") or cfg["egov"]["dataset_uri"],
                             "last_checked_at": now, "last_published_at": now},
                       sync_state=new_state_rows, sync_runs=sync_runs + [{**run, "id": _next_run_id(sync_runs)}])
    try:
        rep = publish(settings, inp, runtime)
        if rep.excluded:
            log.warning("[sync] excluded resources: %s", ",".join(rep.excluded))
    except B.BuildError as exc:
        run.update(status="failed", reason_code=exc.reason_code, message=str(exc)[:200], published=0)
        log.error("[build] checks failed (%s); live database kept", exc.reason_code)
        _record_failure_in_live(settings, run)
    shutil.rmtree(work, ignore_errors=True)
    return run


def rebuild_from_stored(settings: Settings, runtime=None) -> B.BuildReport:
    mains, deletions, meta, sync_state, sync_runs = load_stored(settings.db_path)
    ref = load_reference(settings)
    meta = dict(meta)
    meta["last_published_at"] = utc_now_iso()
    run = {"id": _next_run_id(sync_runs), "started_at": utc_now_iso(), "finished_at": utc_now_iso(), "status": "ok",
           "published": 1, "reason_code": "rebuild_from_stored"}
    return publish(settings, B.BuildInput(mains, deletions, ref, meta=meta, sync_state=sync_state,
                                          sync_runs=sync_runs + [run]), runtime)


def rebuild_from_source(settings: Settings, runtime=None) -> bool:
    """Re-download everything (only after an allowlist/parsing change). Never run by the scheduler."""
    shutil.rmtree(settings.work_dir, ignore_errors=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    return bootstrap(settings, runtime, offline=False)


def status_text(settings: Settings) -> str:
    if not db.quick_check(settings.db_path):
        return "no database"
    conn = db.connect_ro(settings.db_path)
    try:
        meta = db.get_meta(conn)
        vs = [r["label"] for r in conn.execute("SELECT label FROM versions ORDER BY as_of")]
        dl = conn.execute("SELECT COUNT(*) FROM deletion_lists").fetchone()[0]
        run = conn.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()
        lines = [f"build: {meta.get('build_id')}",
                 f"main versions: {len(vs)} ({vs[0]} … {vs[-1]})" if vs else "main versions: 0",
                 f"deletion lists: {dl}",
                 f"last check: {meta.get('last_checked_at')}", f"last publish: {meta.get('last_published_at')}"]
        if run:
            lines.append(f"last run: {run['status']} reason={run['reason_code']} at {run['finished_at']}")
        return "\n".join(lines)
    finally:
        conn.close()


def privacy_check(settings: Settings) -> list[dict]:
    from .privacy import check_connection

    conn = db.connect_ro(settings.db_path)
    try:
        return check_connection(conn)
    except sqlite3.Error as exc:
        return [{"kind": "error", "message": str(exc)}]
    finally:
        conn.close()
