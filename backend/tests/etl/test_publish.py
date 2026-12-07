"""Atomic publication, rollback, idempotence, retention and database privileges."""

from __future__ import annotations

import json
import shutil

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from sportatlas_app.etl.publish import publish_bundle
from sportatlas_app.etl.runtime import EtlError
from tests.etl.helpers import bootstrap, current_bundle


def revisions(engine):
    with engine.connect() as conn:
        return {r.revision_id: r for r in conn.execute(text("SELECT revision_id, status, is_current FROM core.revision"))}


def fake_revision(bundle, tmp_path, n: int):
    """A copy of a bundle under another revision id (as if built from other inputs)."""
    target = tmp_path / f"copy{n}"
    shutil.copytree(bundle, target)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    manifest["revision_id"] = f"r-{n:012x}"
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return target, manifest["revision_id"]


def test_publish_is_idempotent(fx_env):
    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    bundle = current_bundle(settings)
    result = publish_bundle(engine, bundle, settings.revision_retention)
    assert result.status == "already_current"
    revs = revisions(engine)
    assert len(revs) == 1 and next(iter(revs.values())).is_current
    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM core.registration_fact")).scalar()
        manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        assert n == manifest["counts"]["registration_rows"]
        assert conn.execute(text("SELECT count(*) FROM core.geo_asset")).scalar() == 2


def test_failed_publish_rolls_back_and_keeps_the_previous_revision(fx_env, tmp_path):
    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    first = next(iter(revisions(engine)))
    other, rid = fake_revision(current_bundle(settings), tmp_path, 1)
    with pytest.raises(EtlError):
        publish_bundle(engine, other, settings.revision_retention, fail_after_load=True)
    revs = revisions(engine)
    assert set(revs) == {first} and revs[first].is_current
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": rid}).scalar() == 0
    # a corrupted file (constraint violation) rolls back as well
    fact = other / "registration_fact.csv"
    fact.write_text(fact.read_text(encoding="utf-8").replace(",public,", ",charity,", 1), encoding="utf-8")
    with pytest.raises((DBAPIError, psycopg.Error, EtlError)):
        publish_bundle(engine, other, settings.revision_retention)
    assert set(revisions(engine)) == {first}


def test_retention_withdraws_old_revisions_but_keeps_their_row(fx_env, tmp_path):
    settings, engine = fx_env(REVISION_RETENTION="2")
    assert bootstrap(settings, engine)[0] == 0
    first = next(iter(revisions(engine)))
    bundle = current_bundle(settings)
    ids = []
    for n in (1, 2):
        other, rid = fake_revision(bundle, tmp_path, n)
        publish_bundle(engine, other, settings.revision_retention)
        ids.append(rid)
    revs = revisions(engine)
    assert revs[first].status == "withdrawn" and not revs[first].is_current
    assert revs[ids[0]].status == "superseded" and revs[ids[1]].status == "published" and revs[ids[1]].is_current
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": first}).scalar() == 0
        )
        assert conn.execute(text("SELECT count(*) FROM core.snapshot WHERE revision_id = :r"), {"r": first}).scalar() == 0
        assert (
            conn.execute(text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": ids[0]}).scalar() > 0
        )


def test_api_role_cannot_write(fx_env):
    """AC-14: the API login is read-only by privilege, not only by convention."""
    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    api = create_engine(settings.api_url)
    statements = [
        "INSERT INTO core.district (revision_id, code, name) VALUES ('r-000000000000', 'X', 'x')",
        "UPDATE core.revision SET degraded = true",
        "DELETE FROM core.registration_fact",
        "TRUNCATE core.snapshot",
        "CREATE TABLE core.evil (x int)",
        "CREATE TABLE public.evil (x int)",
        "DROP TABLE core.geo_asset",
        "INSERT INTO ops.app_state (key, value) VALUES ('x', '{}')",
        "DELETE FROM catalog.club_name",
    ]
    for stmt in statements:
        for unlock in (False, True):  # also with the read-only default switched off by the session
            with api.connect() as conn:
                if unlock:
                    conn.exec_driver_sql("SET default_transaction_read_only = off")
                    conn.commit()
                with pytest.raises(DBAPIError):
                    conn.exec_driver_sql(stmt)
                    conn.commit()
    api.dispose()  # sessions above changed their own default; a new login gets the role default again
    with api.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.registration_fact")).scalar() > 0
        assert conn.execute(text("SHOW default_transaction_read_only")).scalar() == "on"
    api.dispose()
