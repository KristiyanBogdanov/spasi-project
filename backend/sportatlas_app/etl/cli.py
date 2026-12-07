"""``sportatlas-etl`` - the single entry point of the ETL.

Exit codes: 0 success, 2 finished in a degraded state, 3 another run holds the lock, 1 error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..config import ConfigError, Settings, load_settings
from .runtime import EtlError, configure_logging, prepare_environment, say

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _engine(settings: Settings):
    from ..db.engine import owner_engine

    return owner_engine(settings)


def cmd_db_migrate(settings: Settings, _args) -> int:
    from alembic.config import Config

    from alembic import command

    from ..db.engine import ensure_api_role

    engine = _engine(settings)
    with engine.begin() as conn:
        ensure_api_role(conn, settings.api_password)
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.owner_url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    say("db", "schema is at head; read-only API role is in place")
    return 0


def cmd_reference(settings: Settings, args) -> int:
    from .reference import ensure_reference

    refs = ensure_reference(settings, offline=args.action == "verify" or settings.bootstrap_offline)
    say("reference", f"{len(refs.files)} files verified, {refs.requests} downloaded, {len(refs.warnings)} warnings")
    return 0


def cmd_pipeline(settings: Settings, args) -> int:
    from .workflow import prepare_inputs, run_pipeline_default

    selection = prepare_inputs(settings)
    run_pipeline_default(settings, selection, force=args.force)
    return 0


def cmd_bundle(settings: Settings, args) -> int:
    from .bundle_verify import build_sensitive_index, official_reference_names, verify_bundle
    from .publish import publish_bundle
    from .reference import ensure_reference
    from .workflow import build_default, prepare_inputs, run_pipeline_default

    if args.action == "build":
        if args.pin_manifest:
            from .baseline import build_pinned

            info = build_pinned(settings, Path(args.pin_manifest), Path(args.out) if args.out else None)
        else:
            refs = ensure_reference(settings, offline=True)
            selection = prepare_inputs(settings)
            run_pipeline_default(settings, selection)
            info = build_default(settings, refs, selection, Path(args.out) if args.out else None)
        print(info.path)
        return 0
    bundle_dir = Path(args.dir)
    if args.action == "verify":
        manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
        expected = None
        if manifest["data_mode"] == "fixture":
            expected = {"districts": manifest["counts"]["districts"], "municipalities": manifest["counts"]["municipalities"]}
        checks = verify_bundle(
            bundle_dir,
            build_sensitive_index(settings.egov_raw),
            expected_counts=expected,
            official_names=official_reference_names(settings.nsi_raw),
        )
        for c in checks:
            say(
                "verify",
                f"{'ok  ' if c.passed else ('FAIL' if c.critical else 'warn')} {c.check_id}"
                + (f" - {c.detail}" if c.detail and not c.passed else ""),
            )
        failed = [c for c in checks if c.critical and not c.passed]
        if not failed:
            (bundle_dir / ".verified").write_text("ok\n", encoding="utf-8")
        return 1 if failed else 0
    if args.action == "publish":
        if not (bundle_dir / ".verified").exists():
            raise EtlError("bundle_not_verified", "the bundle has not passed `bundle verify`", "run `bundle verify` first")
        result = publish_bundle(_engine(settings), bundle_dir, settings.revision_retention, force=args.force)
        say("publish", f"{result.revision_id}: {result.status}")
        return 0
    return 1


def cmd_catalog(settings: Settings, args) -> int:
    from .catalog import clear_catalog, load_catalog

    if args.action == "clear":
        clear_catalog(_engine(settings))
        return 0
    if not settings.catalog_enabled:
        raise EtlError("feature_disabled", "CATALOG_ENABLED is false", "set CATALOG_ENABLED=true in the local .env (L-02)")
    load_catalog(_engine(settings), settings.processed / "catalog_names.parquet")
    return 0


def cmd_revisions(settings: Settings, args) -> int:
    from .publish import list_revisions, prune_revisions

    engine = _engine(settings)
    if args.action == "prune":
        with engine.begin() as conn:
            withdrawn = prune_revisions(conn, args.keep)
        say("revisions", f"withdrawn: {', '.join(withdrawn) if withdrawn else 'none'}")
    with engine.connect() as conn:
        for r in list_revisions(conn):
            say(
                "revisions",
                f"{r['revision_id']} {r['status']:<10} current={r['is_current']} mode={r['data_mode']} "
                f"degraded={r['degraded']} latest={r['latest_active_label']} published={r['published_at']}",
            )
    return 0


def cmd_verify_baseline(settings: Settings, args) -> int:
    from .baseline import verify_baseline

    return verify_baseline(settings, Path(args.tables) if args.tables else None, Path(args.expected) if args.expected else None)


def cmd_bootstrap(settings: Settings, args) -> int:
    from .bootstrap import run_bootstrap

    return run_bootstrap(
        settings,
        offline=args.offline or settings.bootstrap_offline,
        allow_partial=args.allow_partial or settings.bootstrap_allow_partial,
        force=args.force,
    )


def cmd_sync(settings: Settings, args) -> int:
    from .sync_runner import run_sync_command

    if args.mode in ("backfill", "recheck") and not args.i_understand_bulk_download:
        raise EtlError(
            "bulk_download_not_confirmed",
            f"--mode {args.mode} downloads many files",
            "add --i-understand-bulk-download if this is intended",
        )
    return run_sync_command(
        settings, mode=args.mode, dry_run=args.dry_run, replay_quarantine=args.replay_quarantine, allow_partial=args.allow_partial
    )


def cmd_schedule(settings: Settings, _args) -> int:
    from .scheduler import run_scheduler

    return run_scheduler(settings)


def cmd_purge_raw(settings: Settings, args) -> int:
    import shutil

    if not args.yes:
        raise EtlError("confirmation_required", "purge-raw deletes the raw cache and the quarantine", "add --yes")
    removed = 0
    for sub in ("resources", "quarantine", "api"):
        target = settings.egov_raw / sub
        if target.exists():
            removed += sum(1 for p in target.rglob("*") if p.is_file())
            shutil.rmtree(target)
    state = settings.egov_raw / "state"
    if state.exists():
        shutil.rmtree(state)
    say("purge-raw", f"removed {removed} raw files; published revisions stay available, a new revision needs a new download")
    return 0


def cmd_status(settings: Settings, _args) -> int:
    from sqlalchemy import text

    from .publish import current_revision, get_state

    with _engine(settings).connect() as conn:
        cur = current_revision(conn)
        say(
            "status",
            f"current revision: {cur['revision_id'] if cur else 'none'}"
            + (
                f" (latest version {cur['latest_active_label']}, mode {cur['data_mode']}, degraded={cur['degraded']})"
                if cur
                else ""
            ),
        )
        for key in ("bootstrap", "last_checked_at", "last_successful_publish_at", "latest_snapshot_label"):
            say("status", f"{key}: {json.dumps(get_state(conn, key), ensure_ascii=False)}")
        runs = (
            conn.execute(
                text(
                    "SELECT run_id, kind, mode, status, started_at, finished_at, reason_codes FROM ops.sync_run "
                    "ORDER BY run_id DESC LIMIT 5"
                )
            )
            .mappings()
            .all()
        )
        for r in runs:
            say(
                "status",
                f"run {r['run_id']} {r['kind']}/{r['mode']} {r['status']} started {r['started_at']} "
                f"reasons={list(r['reason_codes'])}",
            )
    say(
        "status",
        f"catalog={'enabled' if settings.catalog_enabled else 'disabled'} "
        f"scheduler={'enabled' if settings.scheduler_enabled else 'disabled'} source={settings.bootstrap_source}",
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sportatlas-etl", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    db = sub.add_parser("db", help="database schema")
    db.add_argument("action", choices=["migrate"])
    db.set_defaults(func=cmd_db_migrate)

    bs = sub.add_parser("bootstrap", help="initial, idempotent load")
    bs.add_argument("--offline", action="store_true", help="no network; use only the cache")
    bs.add_argument("--allow-partial", action="store_true", help="publish even when a resource could not be downloaded")
    bs.add_argument("--force", action="store_true", help="run every step even when the bootstrap already completed")
    bs.set_defaults(func=cmd_bootstrap)

    sy = sub.add_parser("sync", help="check the portal for new or changed resources")
    sy.add_argument("--mode", choices=["incremental", "backfill", "recheck"], default="incremental")
    sy.add_argument("--dry-run", action="store_true", help="stop after bundle verification; nothing is published")
    sy.add_argument("--replay-quarantine", action="store_true", help="re-validate quarantined payloads without the network")
    sy.add_argument("--allow-partial", action="store_true")
    sy.add_argument("--i-understand-bulk-download", action="store_true")
    sy.set_defaults(func=cmd_sync)

    sc = sub.add_parser("schedule", help="daily sync loop (refuses to start when the scheduler is disabled)")
    sc.set_defaults(func=cmd_schedule)

    rf = sub.add_parser("reference", help="NSI reference files")
    rf.add_argument("action", choices=["fetch", "verify"])
    rf.set_defaults(func=cmd_reference)

    pl = sub.add_parser("pipeline", help="offline profile -> normalize -> history")
    pl.add_argument("action", choices=["run"])
    pl.add_argument("--force", action="store_true")
    pl.set_defaults(func=cmd_pipeline)

    bu = sub.add_parser("bundle", help="build, verify or publish a bundle")
    bsub = bu.add_subparsers(dest="action", required=True)
    b_build = bsub.add_parser("build")
    b_build.add_argument("--pin-manifest")
    b_build.add_argument("--out")
    b_verify = bsub.add_parser("verify")
    b_verify.add_argument("dir")
    b_publish = bsub.add_parser("publish")
    b_publish.add_argument("dir")
    b_publish.add_argument("--force", action="store_true")
    bu.set_defaults(func=cmd_bundle)

    ca = sub.add_parser("catalog", help="load or clear the conditional catalogue names")
    ca.add_argument("action", choices=["load", "clear"])
    ca.set_defaults(func=cmd_catalog)

    rv = sub.add_parser("revisions", help="list or prune published revisions")
    rv.add_argument("action", choices=["list", "prune"])
    rv.add_argument("--keep", type=int, default=5)
    rv.set_defaults(func=cmd_revisions)

    vb = sub.add_parser("verify-baseline", help="control values on the pinned baseline resources")
    vb.add_argument("--tables", help="directory with the analysis tables (default: data-analysis/reports/tables)")
    vb.add_argument("--expected", help="JSON file with the expected control values")
    vb.set_defaults(func=cmd_verify_baseline)

    pr = sub.add_parser("purge-raw", help="delete the raw cache and the quarantine (L-01)")
    pr.add_argument("--yes", action="store_true")
    pr.set_defaults(func=cmd_purge_raw)

    st = sub.add_parser("status", help="current state in a readable form")
    st.set_defaults(func=cmd_status)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"[config] ERROR invalid configuration: {exc}", file=sys.stderr)
        return 1
    configure_logging(settings.log_level)
    prepare_environment(settings)
    try:
        return int(args.func(settings, args))
    except EtlError as exc:
        say(args.command, f"ERROR {exc.code}: {exc}" + (f" | what to do: {exc.hint}" if exc.hint else ""))
        return exc.exit_code
    except KeyboardInterrupt:
        say(args.command, "interrupted; accepted files and state are on disk, re-run to continue")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
