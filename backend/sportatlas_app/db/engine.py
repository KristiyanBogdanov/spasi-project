"""Engines for the two database roles and small helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, create_engine, text

from ..config import API_ROLE, Settings

ADVISORY_LOCK_KEY = 7_316_442_019  # arbitrary constant shared by every ETL run


def owner_engine(settings: Settings) -> Engine:
    """Read-write engine used by migrations and the ETL only."""
    return create_engine(settings.owner_url, pool_pre_ping=True, future=True)


def api_engine(settings: Settings) -> Engine:
    """Engine of the read-only API role."""
    return create_engine(settings.api_url, pool_pre_ping=True, pool_size=10, max_overflow=10, pool_recycle=1800, future=True)


def ensure_api_role(conn: Connection, password: str) -> None:
    """Create or update the read-only login role (idempotent). Privileges come from the migration."""
    exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": API_ROLE}).scalar()
    # Role names cannot be bound as parameters; API_ROLE is a module constant, the password is quoted
    # by the server-side format() call.
    verb = "ALTER" if exists else "CREATE"
    stmt = conn.execute(
        text("SELECT format('%s ROLE %I LOGIN PASSWORD %L', CAST(:verb AS text), CAST(:role AS text), CAST(:pw AS text))"),
        {"verb": verb, "role": API_ROLE, "pw": password},
    ).scalar_one()
    conn.exec_driver_sql(stmt)
    conn.exec_driver_sql(f"ALTER ROLE {API_ROLE} SET default_transaction_read_only = on")


@contextmanager
def advisory_lock(engine: Engine) -> Iterator[bool]:
    """Session-level advisory lock held on a dedicated connection; yields False when it is taken."""
    conn = engine.connect()
    try:
        got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK_KEY}).scalar())
        conn.commit()
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})
                conn.commit()
    finally:
        conn.close()
