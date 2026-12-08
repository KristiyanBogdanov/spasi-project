"""Discovery, download and the ``sync`` command. Shared by the bootstrap (same pipeline, other scope)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from sqlalchemy import Engine, text

from ..config import Settings
from .inventory import load_reviewed, reconcile_reviewed, select_inputs
from .progress import RunRecorder
from .publish import current_revision, publish_bundle, set_state
from .runtime import EtlError, check_data_mode, read_json, say, source_config, utc_now, write_json_atomic


class AccessDenied(Exception):
    """The source answered 401/403: stop immediately, never retry aggressively."""


def make_transport(settings: Settings):
    """The official portal API, or the synthetic source in fixture mode."""
    if settings.bootstrap_source == "fixture":
        from .fixture_source import FixtureTransport

        return FixtureTransport({f for f in settings.fixture_scenario.split(",") if f and f != "base"})
    from sportatlas.portal import EgovTransport

    return EgovTransport(source_config(settings), api_cache_dir=settings.egov_raw / "api")


def reviewed_for(settings: Settings, transport=None) -> dict[str, dict]:
    reviewed = load_reviewed()
    if settings.bootstrap_source == "fixture":
        transport = transport or make_transport(settings)
        reviewed = {**reviewed, **transport.reviewed_exclusions()}
    return reviewed


def request_count(transport) -> int:
    http = getattr(transport, "http", None)
    return len(http.request_log) if http is not None else int(getattr(transport, "request_count", 0))


def discover(settings: Settings, transport, log_tag: str) -> dict:
    """Dataset details, terms of use and the complete resource listing (all pages).

    An incomplete or duplicated listing aborts the run without touching accepted data (SY-01).
    """
    from sportatlas.sync import TransportError, check_listing

    cfg = source_config(settings)
    path = settings.egov_raw / "state" / "discovery.json"
    previous = read_json(path, {"resources": []})
    try:
        details = transport.dataset_details()
        terms = None
        try:
            terms = transport.terms_of_use(details.get("terms_of_use_id", 1))
        except TransportError:
            terms = previous.get("terms_of_use")
        resources, total = transport.list_resources()
    except TransportError as exc:
        code = "access_denied" if any(s in str(exc) for s in ("401", "403")) else "source_unavailable"
        raise EtlError(
            code,
            f"the portal API could not be reached ({code})",
            "nothing was changed; check the connection and re-run `docker compose up bootstrap` (or `sportatlas-etl sync`)",
        ) from exc
    problems = check_listing(resources, total)
    if problems:
        raise EtlError(
            "incomplete_listing",
            f"the resource listing is not complete ({', '.join(problems)})",
            "nothing was changed; re-run later",
        )
    listed = {str(r["id"]) for r in resources}
    kept = []
    for old in previous.get("resources", []):
        if str(old["id"]) not in listed:  # vanished from the portal: remembered, never deleted silently
            kept.append({**old, "vanished": True})
    out = {
        "discovered_at": utc_now(),
        "dataset_uri": cfg["egov"]["dataset_uri"],
        "dataset": details,
        "terms_of_use": terms,
        "total_records_reported": total,
        "listing_problems": [],
        "resources": resources + kept,
        "resource_metadata": {},
        "resource_schema": {},
        "errors": [],
    }
    write_json_atomic(path, out)
    say(log_tag, f"listing complete: {len(resources)} resources" + (f", {len(kept)} no longer listed" if kept else ""))
    return {"listed": resources, "total": total, "vanished": [str(r["id"]) for r in kept]}


class _ListingTransport:
    """Serves the listing fetched by ``discover`` (no second request) and reports download progress."""

    def __init__(
        self, inner, resources: list[dict], total: int | None, planned: int, on_progress: Callable[[int, int, float], None]
    ):
        self.inner, self.resources, self.total = inner, resources, total
        self.planned, self.done, self.started = planned, 0, time.monotonic()
        self.on_progress = on_progress

    def list_resources(self):
        return list(self.resources), self.total

    def download(self, resource: dict):
        result = self.inner.download(resource)
        if result.status in (401, 403):
            raise AccessDenied(str(result.status))
        self.done += 1
        self.on_progress(self.done, self.planned, time.monotonic() - self.started)
        return result


def fetch_registry(
    settings: Settings,
    transport,
    listing: dict,
    mode: str,
    reviewed: dict[str, dict],
    log_tag: str,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """Run one ``run_sync`` cycle on the already fetched listing. Accepted files are saved immediately."""
    from sportatlas.sync import Store, _needs_fetch, run_sync

    reconcile_reviewed(settings, reviewed)  # a payload reviewed since the last run is not downloaded again
    store = Store(settings.egov_raw)
    state = store.load_state()
    planned = sum(1 for r in listing["listed"] if _needs_fetch(mode, r, state["resources"].get(str(r["id"])))[0])

    def progress(done: int, total: int, elapsed: float) -> None:
        left = (elapsed / done) * (total - done) if done else 0
        say(log_tag, f"downloaded {done}/{total} resources ~{int(left // 60):02d}:{int(left % 60):02d} left")
        if on_progress:
            on_progress(done, total)

    wrapped = _ListingTransport(transport, listing["listed"], listing["total"], planned, progress)
    try:
        report = run_sync(wrapped, store, mode=mode, reviewed=reviewed)
    except AccessDenied as exc:
        raise EtlError(
            "access_denied",
            f"the portal answered HTTP {exc} for a download",
            "the step stopped without retrying; check the access conditions of the portal",
        ) from exc
    say(
        log_tag,
        f"{mode}: planned {planned}, accepted {len(report['new_versions'])}, unchanged {len(report['unchanged'])}, "
        f"quarantined {len(report['quarantined'])}, reviewed exclusions {len(report['reviewed_exclusions'])}, "
        f"failed {len(report['failed'])}, duplicates {len(report['duplicates'])}, vanished {len(report['vanished'])}",
    )
    return report


def has_accepted_versions(settings: Settings) -> bool:
    state = read_json(settings.egov_raw / "state" / "sync_state.json", {"resources": {}})
    return any(r.get("versions") for r in state["resources"].values())


def revision_basis_matches(conn, selection, rules: dict, reference: dict, data_mode: str) -> bool:
    """True when the current revision was built from exactly these inputs, statuses, rules and references."""
    row = conn.execute(text("SELECT manifest FROM core.revision WHERE is_current")).first()
    if not row:
        return False
    m = row[0]
    return (
        m.get("input_manifest_hash") == selection.input_manifest_hash
        and m.get("resource_status_hash") == selection.status_hash
        and m.get("rules") == rules
        and m.get("reference", {}).get("files") == reference
        and m.get("data_mode") == data_mode
    )


def run_sync_command(
    settings: Settings,
    mode: str = "incremental",
    dry_run: bool = False,
    replay_quarantine: bool = False,
    allow_partial: bool = False,
    engine: Engine | None = None,
    transport=None,
) -> int:
    """``sportatlas-etl sync``. Exit codes: 0 ok / no change, 2 degraded, 3 lock busy, 1 error."""
    from ..db.engine import advisory_lock, owner_engine
    from ..methodology import PROJECTION_VERSION, methodology_version
    from .bundle_build import _category_notes
    from .pipeline import rules_versions
    from .reference import ensure_reference
    from .workflow import build_default, run_pipeline_default, verify_default

    tag = "sync"
    engine = engine or owner_engine(settings)
    with advisory_lock(engine) as got:
        if not got:
            say(tag, "another run holds the lock; nothing was done")
            return 3
        rec = RunRecorder(engine, "sync", mode + ("+dry-run" if dry_run else "") + ("+replay" if replay_quarantine else ""))
        try:
            check_data_mode(settings)
            transport = transport or make_transport(settings)
            reviewed = reviewed_for(settings, transport)
            if replay_quarantine:
                from sportatlas.sync import QuarantineReplayTransport, Store, run_sync

                disc = read_json(settings.egov_raw / "state" / "discovery.json")
                if not disc:
                    raise EtlError("cache_empty", "there is no cached listing to replay", "run a normal sync first")
                live = [r for r in disc["resources"] if not r.get("vanished")]
                report = run_sync(
                    QuarantineReplayTransport(Store(settings.egov_raw), live, len(live)),
                    Store(settings.egov_raw),
                    mode="backfill",
                    reviewed=reviewed,
                )
                rec.step(
                    "replay",
                    "ok",
                    message=f"released {len(report['new_versions'])}, still quarantined {len(report['quarantined'])}",
                )
            else:
                rec.step("discover", "running")
                listing = discover(settings, transport, tag)
                rec.step("discover", "ok", counter=len(listing["listed"]))
                rec.step("registry", "running")
                report = fetch_registry(settings, transport, listing, mode, reviewed, tag)
                rec.step(
                    "registry",
                    "ok",
                    counter=len(report["new_versions"]),
                    message=f"accepted {len(report['new_versions'])}, quarantined {len(report['quarantined'])}, failed {len(report['failed'])}",
                )
                with engine.begin() as conn:
                    set_state(conn, "last_checked_at", utc_now())
            reconcile_reviewed(settings, reviewed)
            selection = select_inputs(settings, reviewed)
            counts = {
                "resources_listed": len({r["resource_id"] for r in selection.resources}),
                "new_versions": len(report["new_versions"]),
                "quarantined": len(selection.quarantined),
                "pending": len(selection.pending),
                "requests": request_count(transport),
            }
            reasons = sorted({q["reason_code"] for q in selection.quarantined} | {p["reason_code"] for p in selection.pending})
            refs = ensure_reference(settings, offline=True, log_tag=tag)
            rules = {
                **rules_versions(),
                "projection": PROJECTION_VERSION,
                "methodology": methodology_version(),
                "category_notes": _category_notes(settings.bootstrap_source)["version"],
            }
            with engine.connect() as conn:
                unchanged = revision_basis_matches(conn, selection, rules, refs.version_summary(), settings.bootstrap_source)
                cur = current_revision(conn)
            if unchanged:
                say(tag, f"checked: no new data (current revision {cur['revision_id']} is up to date)")
                rec.finish("no_change", counts, reasons, cur["revision_id"])
                return 0
            if selection.pending and not allow_partial:
                ids = ", ".join(f"{p['resource_id']}({p['reason_code']})" for p in selection.pending)
                say(
                    tag,
                    f"NOT PUBLISHED: {len(selection.pending)} resource(s) could not be downloaded: {ids} | what to do: "
                    "re-run the sync later, or use --allow-partial to publish without them",
                )
                rec.finish("degraded", counts, reasons, cur["revision_id"] if cur else None)
                return 2
            rec.step("pipeline", "running")
            run_pipeline_default(settings, selection, log_tag=tag)
            rec.step("pipeline", "ok")
            rec.step("bundle", "running")
            bundle = build_default(settings, refs, selection, log_tag=tag)
            verify_default(settings, bundle, engine, log_tag=tag)
            rec.step("bundle", "ok", message=bundle.revision_id)
            if dry_run:
                say(
                    tag,
                    f"dry run: revision {bundle.revision_id} passed verification and WOULD be published "
                    f"(latest version {bundle.manifest['latest_active_label']}, degraded={bundle.manifest['degraded']}); "
                    "nothing was written to the database",
                )
                rec.finish("ok", {**counts, "dry_run": True}, reasons, None)
                return 0
            rec.step("publish", "running")
            result = publish_bundle(engine, bundle.path, settings.revision_retention, log_tag=tag)
            rec.step("publish", "ok", message=result.status)
            from .bootstrap import sync_catalog

            sync_catalog(settings, engine, tag)
            degraded = bool(bundle.manifest["degraded"])
            say(tag, f"DONE revision {result.revision_id} {result.status} (status: {'degraded' if degraded else 'ok'})")
            rec.finish("degraded" if degraded else "ok", counts, reasons, result.revision_id)
            return 2 if degraded else 0
        except EtlError as exc:
            rec.fail(exc.code, str(exc))
            raise
        except Exception as exc:  # noqa: BLE001 - recorded with a sanitized code, then re-raised
            rec.fail("internal_error", type(exc).__name__)
            raise


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)
