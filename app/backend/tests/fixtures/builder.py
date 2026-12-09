"""Synthetic fixture data directory (milestone 1: schema + versions + meta only)."""
from __future__ import annotations

from pathlib import Path

from sportatlas_app import db


def build_fixture_data_dir(target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    path = target / "sportatlas.sqlite"
    if path.exists():
        path.unlink()
    conn = db.connect_rw(path)
    db.create_schema(conn)
    for k, v in {"build_id": "fixture-1", "built_at": "2026-12-09T00:00:00Z", "schema_version": db.SCHEMA_VERSION,
                 "terms_of_use_name": "Условия за предоставяне на информация без защитени авторски права (CC0).",
                 "dataset_uri": "fixture", "ekatte_as_of": "31.12.2025", "boundaries_version": "2024.1",
                 "boundaries_as_of": "31.12.2024", "last_checked_at": "2026-12-09T01:00:00Z",
                 "last_published_at": "2026-12-09T01:00:00Z", "deletions_without_date": "0"}.items():
        db.set_meta(conn, k, v)
    for i, (label, prec, as_of) in enumerate([("2021-01", "month", "2021-01-31"), ("2025-08-21", "day", "2025-08-21"),
                                              ("2026-09-25", "day", "2026-09-25")]):
        conn.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (i, label, prec, as_of, f"r{i}", "0" * 64,
                                                                     "2026-12-09T00:00:00Z", 0))
    conn.commit()
    conn.close()
    return target
