"""Helpers shared by the ETL tests."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from sportatlas_app.etl.bootstrap import run_bootstrap
from sportatlas_app.etl.fixture_source import FixtureTransport


def bootstrap(settings, engine, scenario: set[str] | None = None, **kw):
    transport = FixtureTransport(scenario or set())
    code = run_bootstrap(settings, engine=engine, transport=transport, **kw)
    return code, transport


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def current_bundle(settings) -> Path:
    dirs = sorted(
        (p for p in settings.bundles.iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda p: p.stat().st_mtime
    )
    return dirs[-1]


def tamper(bundle: Path, name: str, fn) -> None:
    """Rewrite one bundle file and fix its hash in the manifest so deeper checks are reached."""
    path = bundle / name
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    header, body = fn(rows[0], rows[1:])
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(body)
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    for f in manifest["files"]:
        if f["name"] == name:
            f["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            f["rows"] = len(body)
    (bundle / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (bundle / ".verified").unlink(missing_ok=True)


def failed(checks) -> set[str]:
    return {c.check_id for c in checks if c.critical and not c.passed}
