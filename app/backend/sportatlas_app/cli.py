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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sportatlas-app")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="start the API and the scheduler")
    args = parser.parse_args(argv)
    settings = Settings()
    settings.ensure_dirs()
    logs.setup_logging(settings.log_level, settings.logs_dir)
    handlers = {"serve": _serve}
    return handlers[args.command](settings, args)


if __name__ == "__main__":
    sys.exit(main())
