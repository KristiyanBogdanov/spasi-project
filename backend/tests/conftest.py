"""Shared test fixtures. Only synthetic data is used; PostgreSQL runs in a throwaway container."""

from __future__ import annotations

import os
import socket
import subprocess
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from sportatlas_app.config import Settings, load_settings

PG_IMAGE = os.environ.get("TEST_PG_IMAGE", "postgres:19.0")
OWNER_PW = "test-owner"
API_PW = "test-api"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def pg_server():
    """Host/port of a PostgreSQL server: TEST_PG_HOST/TEST_PG_PORT, or a temporary Docker container."""
    if os.environ.get("TEST_PG_HOST"):
        yield os.environ["TEST_PG_HOST"], int(os.environ.get("TEST_PG_PORT", "5432"))
        return
    port = _free_port()
    name = f"sportatlas-test-{uuid.uuid4().hex[:8]}"
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                name,
                "-e",
                "POSTGRES_USER=sportatlas_owner",
                "-e",
                f"POSTGRES_PASSWORD={OWNER_PW}",
                "-e",
                "POSTGRES_DB=postgres",
                "-p",
                f"127.0.0.1:{port}:5432",
                "--tmpfs",
                "/var/lib/postgresql",
                PG_IMAGE,
                "-c",
                "fsync=off",
                "-c",
                "full_page_writes=off",
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"PostgreSQL is not available for tests: {type(exc).__name__}")
    try:
        url = f"postgresql+psycopg://sportatlas_owner:{OWNER_PW}@127.0.0.1:{port}/postgres"
        deadline = time.time() + 60
        while True:
            try:
                with create_engine(url).connect() as conn:
                    conn.execute(text("SELECT 1"))
                break
            except Exception:  # noqa: BLE001
                if time.time() > deadline:
                    raise
                time.sleep(0.5)
        yield "127.0.0.1", port
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def make_settings(monkeypatch, pg_server, db_name: str, data_dir: Path, **env: str) -> Settings:
    host, port = pg_server
    base = {
        "POSTGRES_HOST": host,
        "POSTGRES_PORT": str(port),
        "POSTGRES_DB": db_name,
        "POSTGRES_OWNER_PASSWORD": os.environ.get("TEST_PG_OWNER_PASSWORD", OWNER_PW),
        "POSTGRES_API_PASSWORD": API_PW,
        "SPORTATLAS_DATA_DIR": str(data_dir),
        "BOOTSTRAP_SOURCE": "fixture",
        "CATALOG_ENABLED": "false",
        "SYNC_SCHEDULER_ENABLED": "false",
        "FIXTURE_SCENARIO": "base",
        "LOG_LEVEL": "WARNING",
    }
    base.update(env)
    for key in (
        "BOOTSTRAP_OFFLINE",
        "BOOTSTRAP_ALLOW_PARTIAL",
        "REVISION_RETENTION",
        "RATE_LIMIT_PER_MINUTE",
        "RATE_LIMIT_EXPORT_PER_MINUTE",
        "OPERATOR_CONTACT",
        "HTTP_MIN_INTERVAL_S",
        "SYNC_DAILY_AT",
        "SYNC_MONTHLY_RECHECK",
        "CORS_DEV_ORIGIN",
        "TRUSTED_PROXY_HOSTS",
    ):
        if key not in base:
            monkeypatch.delenv(key, raising=False)
    for key, value in base.items():
        monkeypatch.setenv(key, value)
    return load_settings()


@pytest.fixture
def fresh_db(pg_server):
    """Name of a new, migrated database (dropped afterwards)."""
    from sportatlas_app.etl.cli import cmd_db_migrate

    host, port = pg_server
    owner_pw = os.environ.get("TEST_PG_OWNER_PASSWORD", OWNER_PW)
    admin = create_engine(
        f"postgresql+psycopg://sportatlas_owner:{owner_pw}@{host}:{port}/postgres", isolation_level="AUTOCOMMIT"
    )
    created: list[str] = []

    def create(monkeypatch, data_dir: Path, **env: str) -> Settings:
        name = f"t_{uuid.uuid4().hex[:12]}"
        with admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE DATABASE {name}")
        created.append(name)
        settings = make_settings(monkeypatch, pg_server, name, data_dir, **env)
        cmd_db_migrate(settings, None)
        return settings

    yield create
    for name in created:
        with admin.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    admin.dispose()


@pytest.fixture
def fx_env(fresh_db, monkeypatch, tmp_path):
    """Factory: (settings, engine) for a fixture-mode environment with its own database and data dir."""
    from sportatlas_app.db.engine import owner_engine
    from sportatlas_app.etl.runtime import configure_logging, prepare_environment

    engines = []

    def make(**env: str):
        settings = fresh_db(monkeypatch, tmp_path / "data", **env)
        configure_logging("WARNING")
        prepare_environment(settings)
        engine = owner_engine(settings)
        engines.append(engine)
        return settings, engine

    yield make
    for e in engines:
        e.dispose()


def reload_settings(monkeypatch, **env: str) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return load_settings()
