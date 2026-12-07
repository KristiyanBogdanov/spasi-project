"""Scope guards (D-12, AC-12): no demographic code, no import of the archived population module."""

from __future__ import annotations

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
FORBIDDEN_IMPORT = re.compile(r"sportatlas\.population|from\s+sportatlas\s+import\s+[^\n]*\bpopulation\b|scripts[./]population")
DEMOGRAPHIC = re.compile(r"population|per_capita|per_10k|inhabitants|census", re.IGNORECASE)


def product_sources() -> list[Path]:
    files = [p for p in (BACKEND / "sportatlas_app").rglob("*.py")]
    files += [p for p in (BACKEND / "alembic").rglob("*.py")]
    files += [p for p in (REPO / "ops").rglob("*") if p.is_file() and not p.name.startswith(".")]
    files += [p for p in REPO.glob("compose*.yaml")]
    return files


def test_product_never_imports_the_archived_population_module():
    offenders = [str(p.relative_to(REPO)) for p in product_sources() if FORBIDDEN_IMPORT.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_no_demographic_identifiers_in_schema_and_domain():
    allowed = {"privacy_check.py", "bundle_verify.py"}  # they hold the list of words that are rejected
    offenders = []
    for p in product_sources():
        if p.name in allowed or p.suffix != ".py":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            if DEMOGRAPHIC.search(line):
                offenders.append(f"{p.relative_to(REPO)}:{n}")
    assert offenders == []


def test_etl_pipeline_runs_only_the_three_core_steps():
    from sportatlas_app.etl.pipeline import STEPS

    assert STEPS == ["profile.py", "normalize.py", "history.py"]
