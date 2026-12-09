#!/usr/bin/env python3
"""Build a fixture data directory (synthetic data only) for local runs and the Docker smoke test.

Usage: python scripts/make_fixture_db.py <data_dir>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from fixtures.builder import build_fixture_data_dir  # noqa: E402


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "data-fixture")
    build_fixture_data_dir(target)
    print(f"fixture data directory ready: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
