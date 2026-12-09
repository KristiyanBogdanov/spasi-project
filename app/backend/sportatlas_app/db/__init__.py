"""SQLite access helpers: schema, connections, collation."""
from __future__ import annotations

import sqlite3
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = "1"


def schema_sql() -> str:
    return resources.files("sportatlas_app.db").joinpath("schema.sql").read_text(encoding="utf-8")


def bg_key(value: str | None) -> str:
    """Sort key for Bulgarian text: case-insensitive; Unicode order of Cyrillic equals the Bulgarian alphabet."""
    return (value or "").casefold()


def _collate_bg(a: str, b: str) -> int:
    ka, kb = bg_key(a), bg_key(b)
    return (ka > kb) - (ka < kb)


def _lower(value):
    return value.casefold() if isinstance(value, str) else value


def _prepare(conn: sqlite3.Connection) -> sqlite3.Connection:
    conn.row_factory = sqlite3.Row
    conn.create_collation("bg", _collate_bg)
    conn.create_function("lower_bg", 1, _lower, deterministic=True)
    return conn


def connect_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    return _prepare(conn)


def connect_rw(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    return _prepare(conn)


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(schema_sql())


def get_meta(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}


def set_meta(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (key, str(value)))


def quick_check(path: Path) -> bool:
    """True if the file exists, opens and has the expected schema version."""
    if not path.exists():
        return False
    try:
        conn = connect_ro(path)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            return row is not None and row["value"] == SCHEMA_VERSION
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
