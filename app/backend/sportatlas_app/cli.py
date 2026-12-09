"""Command line: `sportatlas-app <command>` (spec §7.3)."""
from __future__ import annotations

import argparse
import sys

from . import logs
from .config import Settings


def _serve(settings: Settings, _args) -> int:
    import uvicorn

    from .api.app import create_app

    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower(),
                proxy_headers=True)
    return 0


def _bootstrap(settings: Settings, args) -> int:
    from .etl import orchestrate

    return 0 if orchestrate.bootstrap(settings, offline=args.offline) else 1


def _sync(settings: Settings, _args) -> int:
    from .etl import orchestrate

    run = orchestrate.daily_check(settings)
    print(f"sync: {run.get('status')} reason={run.get('reason_code')} published={run.get('published')}")
    return 0 if run.get("status") in ("ok", "partial", "skipped") else 1


def _rebuild(settings: Settings, args) -> int:
    from .etl import orchestrate

    if args.from_source:
        if not args.i_understand_bulk_download:
            print("rebuild --from-source re-downloads every resource; add --i-understand-bulk-download", file=sys.stderr)
            return 2
        return 0 if orchestrate.rebuild_from_source(settings) else 1
    rep = orchestrate.rebuild_from_stored(settings)
    print(f"rebuilt: {rep.versions} versions, {rep.club_rows} club rows, build {rep.build_id}")
    return 0


def _status(settings: Settings, _args) -> int:
    from .etl import orchestrate

    print(orchestrate.status_text(settings))
    return 0


def _privacy(settings: Settings, _args) -> int:
    from .etl import orchestrate

    findings = orchestrate.privacy_check(settings)
    for f in findings:
        print(f"{f.get('kind')}: {f.get('table', '')}.{f.get('column', '')}")
    print(f"privacy-check: {len(findings)} findings")
    return 0 if not findings else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sportatlas-app")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="start the API and the scheduler")
    b = sub.add_parser("bootstrap", help="first full build")
    b.add_argument("--offline", action="store_true", help="use only what is in work/ and reference/")
    sub.add_parser("sync", help="one daily check now")
    r = sub.add_parser("rebuild", help="rebuild the database")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-stored", action="store_true", help="rebuild derived tables from stored rows (no network)")
    g.add_argument("--from-source", action="store_true", help="re-download everything and rebuild")
    r.add_argument("--i-understand-bulk-download", action="store_true")
    sub.add_parser("status", help="versions, last check, last publish, last run")
    sub.add_parser("privacy-check", help="privacy checks on the live database")
    args = parser.parse_args(argv)
    settings = Settings()
    settings.ensure_dirs()
    logs.setup_logging(settings.log_level, settings.logs_dir)
    handlers = {"serve": _serve, "bootstrap": _bootstrap, "sync": _sync, "rebuild": _rebuild, "status": _status,
                "privacy-check": _privacy}
    return handlers[args.command](settings, args)


if __name__ == "__main__":
    sys.exit(main())
