"""Initial, idempotent load executed on every ``docker compose up``.

Each step is idempotent and records its state in ``work/state/bootstrap_state.json``, in
``ops.sync_run.steps`` and in ``ops.app_state['bootstrap']`` (shown by the UI while there is no
published data). An interrupted run continues from the step that did not finish.
"""

from __future__ import annotations

import time

from sqlalchemy import Engine, text

from ..config import Settings
from .inventory import reconcile_reviewed, select_inputs
from .progress import RunRecorder
from .publish import current_revision, get_state, publish_bundle, set_state
from .runtime import EtlError, check_data_mode, read_json, say, utc_now, write_json_atomic

STEP_NAMES = ["reference", "discover", "registry", "pipeline", "bundle", "publish", "catalog", "finalize"]
TOTAL = len(STEP_NAMES) + 1  # + preflight
TAG = "bootstrap"


def sync_catalog(settings: Settings, engine: Engine, log_tag: str = TAG, only_if_needed: bool = False) -> str:
    """Bring ``catalog.club_name`` in line with the flag: loaded when enabled, empty when disabled."""
    from .catalog import clear_catalog, load_catalog

    if settings.catalog_enabled and only_if_needed:
        with engine.connect() as conn:
            loaded = conn.execute(
                text("SELECT count(*) FROM catalog.club_name c JOIN core.revision r USING (revision_id) WHERE r.is_current")
            ).scalar()
        if loaded:
            return "loaded"

    if not settings.catalog_enabled:
        with engine.connect() as conn:
            n = conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar()
        if n:
            clear_catalog(engine, log_tag)
        else:
            say(log_tag, "catalogue is disabled; no organisation names are stored")
        return "disabled"
    load_catalog(engine, settings.processed / "catalog_names.parquet", log_tag)
    return "loaded"


class _State:
    def __init__(self, settings: Settings, engine: Engine):
        self.path = settings.state_dir / "bootstrap_state.json"
        self.engine = engine
        self.data = read_json(self.path, {"steps": {}})
        self.started = time.monotonic()

    def mark(self, step: str, status: str, **detail) -> None:
        self.data["steps"][step] = {"status": status, "at": utc_now(), **detail}
        write_json_atomic(self.path, self.data)

    def publish_progress(self, state: str, step: str, step_no: int, message: str, progress: dict | None = None, **extra) -> None:
        payload = {
            "state": state,
            "step": step,
            "step_no": step_no,
            "steps_total": TOTAL,
            "message": message,
            "progress": progress,
            "updated_at": utc_now(),
            **extra,
        }
        with self.engine.begin() as conn:
            previous = get_state(conn, "bootstrap", {}) or {}
            for keep in ("completed_at", "revision_id"):
                if keep in previous and keep not in payload:
                    payload[keep] = previous[keep]
            set_state(conn, "bootstrap", payload)


def _preflight(settings: Settings, engine: Engine) -> None:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM core.revision LIMIT 1"))
    except Exception as exc:  # noqa: BLE001
        raise EtlError(
            "database_not_ready",
            "the database is unreachable or not migrated",
            "start the `migrate` service first (docker compose up runs it automatically)",
        ) from exc
    for d in (settings.data_dir, settings.state_dir, settings.egov_raw, settings.nsi_raw, settings.processed, settings.bundles):
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            raise EtlError(
                "data_dir_not_writable",
                f"the data directory is not writable ({d.name})",
                "check SPORTATLAS_DATA_HOST_DIR and its permissions",
            ) from exc


def run_bootstrap(
    settings: Settings,
    offline: bool = False,
    allow_partial: bool = False,
    force: bool = False,
    engine: Engine | None = None,
    transport=None,
) -> int:
    from ..db.engine import advisory_lock, owner_engine
    from .reference import ensure_reference
    from .sync_runner import discover, fetch_registry, has_accepted_versions, make_transport, request_count, reviewed_for
    from .workflow import build_default, run_pipeline_default, verify_default

    engine = engine or owner_engine(settings)
    t0 = time.monotonic()
    say(
        TAG,
        f"step 1/{TOTAL} preflight: source={settings.bootstrap_source} offline={offline} "
        f"catalog={'on' if settings.catalog_enabled else 'off'}",
    )
    _preflight(settings, engine)
    check_data_mode(settings)
    with advisory_lock(engine) as got:
        if not got:
            say(TAG, "another bootstrap or sync run holds the lock; nothing was done")
            return 3
        state = _State(settings, engine)
        with engine.connect() as conn:
            cur = current_revision(conn)
            boot = get_state(conn, "bootstrap", {}) or {}
        if cur and boot.get("completed_at") and cur["data_mode"] == settings.bootstrap_source and not force:
            say(TAG, f"Bootstrap already completed (revision {cur['revision_id']}); skipping")
            sync_catalog(settings, engine, only_if_needed=True)
            return 0
        rec = RunRecorder(engine, "bootstrap", "offline" if offline else settings.bootstrap_source)
        step_no = 1

        def begin(name: str, message: str = "") -> None:
            nonlocal step_no
            step_no = STEP_NAMES.index(name) + 2
            rec.step(name, "running", message=message)
            state.publish_progress("running", name, step_no, message or name)

        def done(name: str, message: str = "", counter: int | None = None) -> None:
            rec.step(name, "ok", counter=counter, message=message)
            state.mark(name, "ok", message=message)

        try:
            # ---- 2 reference ----
            begin("reference", "NSI reference files")
            if settings.bootstrap_source == "fixture":
                from .fixture_source import ensure_fixture_reference
                from .runtime import source_config

                created = ensure_fixture_reference(settings.nsi_raw, source_config(settings))
                say(TAG, f"step {step_no}/{TOTAL} reference: synthetic reference prepared ({created} files created)")
            refs = ensure_reference(settings, offline=offline, log_tag=f"{TAG} step {step_no}/{TOTAL} reference:")
            done("reference", f"{len(refs.files)} files, {refs.requests} downloaded", refs.requests)

            # ---- 3 discover + 4 registry ----
            report = None
            requests = refs.requests
            if offline:
                if not has_accepted_versions(settings):
                    raise EtlError(
                        "cache_empty",
                        "offline mode needs a filled cache, but no accepted resource was found",
                        "run once without --offline (BOOTSTRAP_OFFLINE=false)",
                    )
                say(TAG, f"step 3/{TOTAL} discover: skipped (offline)")
                say(TAG, f"step 4/{TOTAL} registry: skipped (offline); using the cached resources")
                rec.step("discover", "skipped")
                rec.step("registry", "skipped")
                transport = transport or (make_transport(settings) if settings.bootstrap_source == "fixture" else None)
                reviewed = reviewed_for(settings, transport)
            else:
                transport = transport or make_transport(settings)
                reviewed = reviewed_for(settings, transport)
                begin("discover", "resource listing")
                listing = discover(settings, transport, f"{TAG} step {step_no}/{TOTAL} discover:")
                done("discover", f"{len(listing['listed'])} resources listed", len(listing["listed"]))
                mode = "incremental" if has_accepted_versions(settings) else "backfill"
                begin("registry", f"downloading resources ({mode})")
                tag = f"{TAG} step {step_no}/{TOTAL} registry:"

                def on_progress(n: int, total: int) -> None:
                    state.publish_progress(
                        "running", "registry", step_no, f"downloaded {n}/{total} resources", {"done": n, "total": total}
                    )

                report = fetch_registry(settings, transport, listing, mode, reviewed, tag, on_progress)
                requests += request_count(transport)
                done(
                    "registry",
                    f"accepted {len(report['new_versions'])}, quarantined {len(report['quarantined'])}, "
                    f"failed {len(report['failed'])}",
                    len(report["new_versions"]),
                )
                with engine.begin() as conn:
                    set_state(conn, "last_checked_at", utc_now())
            reconcile_reviewed(settings, reviewed)
            selection = select_inputs(settings, reviewed)
            reasons = sorted({q["reason_code"] for q in selection.quarantined} | {p["reason_code"] for p in selection.pending})
            counts = {
                "resources": len({r["resource_id"] for r in selection.resources}),
                "used": len(selection.pin),
                "quarantined": len(selection.quarantined),
                "pending": len(selection.pending),
                "requests": requests,
            }
            if selection.pending and not allow_partial:
                ids = ", ".join(f"{p['resource_id']} ({p['reason_code']})" for p in selection.pending)
                msg = (
                    f"{len(selection.pending)} resource(s) could not be downloaded: {ids}. Nothing was published. "
                    "What to do: re-run `docker compose up bootstrap` (only the missing files are downloaded), or set "
                    "BOOTSTRAP_ALLOW_PARTIAL=true to publish without them."
                )
                say(TAG, f"INCOMPLETE {msg}")
                state.publish_progress("incomplete", "registry", 4, msg, missing=selection.pending)
                rec.finish("degraded", counts, reasons, None)
                return 2
            for q in selection.quarantined:
                say(TAG, f"resource {q['resource_id']} is excluded ({q['reason_code']}); the revision will be marked degraded")

            # ---- 5 pipeline ----
            begin("pipeline", "profile, normalize, history")
            result = run_pipeline_default(settings, selection, log_tag=f"{TAG} step {step_no}/{TOTAL} pipeline:")
            done("pipeline", "skipped (inputs unchanged)" if result["skipped"] else "ok")

            # ---- 6 bundle ----
            begin("bundle", "minimal projection, geometries, checks")
            tag = f"{TAG} step {step_no}/{TOTAL} bundle:"
            bundle = build_default(settings, refs, selection, log_tag=tag)
            verify_default(settings, bundle, engine, log_tag=tag)
            c = bundle.manifest["counts"]
            done(
                "bundle",
                f"{bundle.revision_id}: {c['active_snapshots']} active snapshots, {c['deletion_lists']} deletion lists, "
                f"{c['registration_rows']} rows",
                c["registration_rows"],
            )

            # ---- 7 publish ----
            begin("publish", "atomic publication")
            pub = publish_bundle(
                engine, bundle.path, settings.revision_retention, log_tag=f"{TAG} step {step_no}/{TOTAL} publish:"
            )
            done("publish", f"{pub.revision_id} {pub.status}")

            # ---- 8 catalog ----
            begin("catalog", "conditional catalogue")
            outcome = sync_catalog(settings, engine, f"{TAG} step {step_no}/{TOTAL} catalog:")
            done("catalog", outcome)

            # ---- 9 finalize ----
            degraded = bool(bundle.manifest["degraded"])
            elapsed = time.monotonic() - t0
            summary = {
                "revision_id": pub.revision_id,
                "completed_at": utc_now(),
                "duration_s": round(elapsed, 1),
                "requests": requests,
                "degraded": degraded,
                "counts": counts,
            }
            state.mark("finalize", "ok", **summary)
            state.publish_progress("completed", "finalize", TOTAL, "bootstrap completed", None, **summary)
            rec.step("finalize", "ok")
            rec.finish("degraded" if degraded else "ok", {**counts, **c}, reasons, pub.revision_id)
            say(
                TAG,
                f"DONE revision {pub.revision_id} published in {int(elapsed // 60)}m{int(elapsed % 60):02d}s "
                f"(status: {'degraded' if degraded else 'ok'}, network requests: {requests})",
            )
            return 2 if degraded else 0
        except EtlError as exc:
            state.publish_progress(
                "failed",
                STEP_NAMES[max(step_no - 2, 0)],
                step_no,
                f"{exc.code}: {exc}" + (f" What to do: {exc.hint}" if exc.hint else ""),
                error_code=exc.code,
            )
            rec.fail(exc.code, str(exc))
            say(
                TAG,
                f"FAILED at step {step_no}/{TOTAL} ({STEP_NAMES[max(step_no - 2, 0)]}): accepted files and the "
                "current revision (if any) are untouched",
            )
            raise
        except KeyboardInterrupt:
            state.publish_progress(
                "interrupted", STEP_NAMES[max(step_no - 2, 0)], step_no, "interrupted; the next start continues from this step"
            )
            rec.fail("interrupted", "interrupted")
            raise
        except Exception as exc:  # noqa: BLE001
            state.publish_progress(
                "failed",
                STEP_NAMES[max(step_no - 2, 0)],
                step_no,
                f"internal_error: {type(exc).__name__}",
                error_code="internal_error",
            )
            rec.fail("internal_error", type(exc).__name__)
            raise
