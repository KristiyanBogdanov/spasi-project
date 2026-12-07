"""Write the OpenAPI document to a file: ``python -m sportatlas_app.api.export_openapi openapi.json``."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    target = Path(argv[0] if argv else "openapi.json")
    os.environ.setdefault("POSTGRES_HOST", "localhost")
    from sqlalchemy import create_engine

    from ..config import load_settings
    from .main import create_app

    app = create_app(load_settings(), engine=create_engine("postgresql+psycopg://unused@localhost/unused"))
    target.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {target} ({len(app.openapi()['paths'])} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
