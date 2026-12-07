"""``sync`` after the bootstrap: new data, repeats, silent edits, duplicates, failures (AC-13, SY-01..08)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from sportatlas_app.etl.fixture_source import BASE_ACTIVE, FixtureTransport
from sportatlas_app.etl.publish import current_revision, get_state
from sportatlas_app.etl.runtime import EtlError
from sportatlas_app.etl.sync_runner import run_sync_command
from tests.etl.helpers import bootstrap


def sync(settings, engine, scenario=None, **kw):
    transport = FixtureTransport(scenario or set())
    return run_sync_command(settings, engine=engine, transport=transport, **kw), transport


def cur(engine):
    with engine.connect() as conn:
        return current_revision(conn)


def last_run(engine):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT kind, mode, status, counts, reason_codes, revision_id FROM ops.sync_run ORDER BY run_id DESC LIMIT 1")
        ).first()


@pytest.fixture
def env(fx_env):
    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    return settings, engine


def test_no_new_data_is_checked_but_not_published(env):
    settings, engine = env
    first = cur(engine)
    with engine.connect() as conn:
        published = get_state(conn, "last_successful_publish_at")
    code, transport = sync(settings, engine)
    assert code == 0 and transport.downloads == 0  # the listing only; the reviewed exclusion is not re-downloaded
    assert cur(engine)["revision_id"] == first["revision_id"]
    run = last_run(engine)
    assert run.kind == "sync" and run.status == "no_change" and run.revision_id == first["revision_id"]
    with engine.connect() as conn:
        assert get_state(conn, "last_checked_at") is not None
        assert get_state(conn, "last_successful_publish_at") == published  # no fake freshness


def test_new_valid_version_publishes_a_new_revision_and_repeat_is_a_noop(env):
    settings, engine = env
    first = cur(engine)
    code, transport = sync(settings, engine, {"new_snapshot"})
    assert code == 0 and transport.downloads == 2  # one new main-register version and one new deleted list
    second = cur(engine)
    assert second["revision_id"] != first["revision_id"] and second["latest_active_label"] == "2025-09-15"
    with engine.connect() as conn:
        rows = dict(conn.execute(text("SELECT revision_id, status FROM core.revision")).all())
        assert rows[first["revision_id"]] == "superseded" and rows[second["revision_id"]] == "published"
        # the old revision still answers with its own numbers
        assert (
            conn.execute(
                text("SELECT count(*) FROM core.snapshot WHERE revision_id = :r AND kind = 'active'"), {"r": first["revision_id"]}
            ).scalar()
            == BASE_ACTIVE
        )
        assert get_state(conn, "latest_snapshot_label") == "2025-09-15"
    code, transport = sync(settings, engine, {"new_snapshot"})
    assert code == 0 and transport.downloads == 0 and last_run(engine).status == "no_change"
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.revision")).scalar() == 2  # no duplicate revision


def test_same_id_changed_hash_is_a_new_revision_and_history_is_kept(env):
    settings, engine = env
    first = cur(engine)
    code, transport = sync(settings, engine, {"changed_hash"})
    assert code == 0 and transport.downloads == 1
    second = cur(engine)
    assert second["revision_id"] != first["revision_id"]
    assert len(list((settings.egov_raw / "resources" / "900005").glob("*.csv"))) == 2  # both content versions on disk
    with engine.connect() as conn:
        versions = conn.execute(
            text(
                "SELECT content_version, is_latest_content FROM core.source_resource "
                "WHERE revision_id = :r AND resource_id = '900005' ORDER BY 1"
            ),
            {"r": second["revision_id"]},
        ).all()
        assert [tuple(v) for v in versions] == [(1, False), (2, True)]
        old = conn.execute(
            text("SELECT count(*) FROM core.source_resource WHERE revision_id = :r AND resource_id = '900005'"),
            {"r": first["revision_id"]},
        ).scalar()
        assert old == 1


def test_same_content_under_new_id_is_a_duplicate_not_a_new_observation(env):
    settings, engine = env
    code, _ = sync(settings, engine, {"duplicate_content"})
    assert code == 0
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT sr.duplicate_of_resource_id, sr.validation_status FROM core.source_resource sr JOIN core.revision r "
                "USING (revision_id) WHERE r.is_current AND sr.resource_id = '900066'"
            )
        ).first()
        assert row.duplicate_of_resource_id == "900006"
        dup = conn.execute(
            text(
                "SELECT duplicate_of FROM core.snapshot s JOIN core.revision r USING (revision_id) "
                "WHERE r.is_current AND s.label = '2025-08-06'"
            )
        ).scalar()
        assert dup == "A_2025-06-20"  # kept as a separate labelled observation, flagged as identical


def test_vanished_resource_is_marked_missing_and_its_data_is_kept(env):
    settings, engine = env
    code, _ = sync(settings, engine, {"vanished"})
    assert code == 0
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT validation_status, reason_code FROM core.source_resource sr JOIN core.revision r "
                "USING (revision_id) WHERE r.is_current AND sr.resource_id = '900002'"
            )
        ).first()
        assert tuple(row) == ("missing", "vanished_from_listing")
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM core.snapshot s JOIN core.revision r USING (revision_id) "
                    "WHERE r.is_current AND s.kind = 'active'"
                )
            ).scalar()
            == BASE_ACTIVE
        )
    assert list((settings.egov_raw / "resources" / "900002").glob("*.csv"))


@pytest.mark.parametrize("scenario", ["truncated_resource", "schema_change_resource", "wrong_type_resource"])
def test_malformed_new_resource_never_replaces_valid_data(env, scenario):
    settings, engine = env
    first = cur(engine)
    code, _ = sync(settings, engine, {scenario})
    assert code == 2
    second = cur(engine)
    assert second["degraded"] and second["latest_active_label"] == first["latest_active_label"]
    with engine.connect() as conn:
        a = conn.execute(
            text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": first["revision_id"]}
        ).scalar()
        b = conn.execute(
            text("SELECT count(*) FROM core.registration_fact WHERE revision_id = :r"), {"r": second["revision_id"]}
        ).scalar()
        assert a == b
    run = last_run(engine)
    assert run.status == "degraded" and run.reason_codes


def test_pending_resource_blocks_publication_without_allow_partial(env):
    settings, engine = env
    first = cur(engine)
    code, _ = sync(settings, engine, {"new_snapshot", "html_resource"})
    assert code == 2 and cur(engine)["revision_id"] == first["revision_id"]
    assert last_run(engine).status == "degraded"
    code, _ = sync(settings, engine, {"new_snapshot", "html_resource"}, allow_partial=True)
    assert code == 2 and cur(engine)["latest_active_label"] == "2025-09-15" and cur(engine)["degraded"]


def test_source_down_and_incomplete_listing_keep_the_current_revision(env):
    settings, engine = env
    first = cur(engine)
    for scenario, code in (("source_down", "source_unavailable"), ("incomplete_listing", "incomplete_listing")):
        with pytest.raises(EtlError) as err:
            sync(settings, engine, {scenario, "new_snapshot"})
        assert err.value.code == code
        assert cur(engine)["revision_id"] == first["revision_id"]
        run = last_run(engine)
        assert run.status == "error" and list(run.reason_codes) == [code]
    assert sync(settings, engine, {"new_snapshot"})[0] == 0  # recovery on the next run


def test_dry_run_verifies_but_does_not_publish(env):
    settings, engine = env
    first = cur(engine)
    code, _ = sync(settings, engine, {"new_snapshot"}, dry_run=True)
    assert code == 0 and cur(engine)["revision_id"] == first["revision_id"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.revision")).scalar() == 1
    assert last_run(engine).counts["dry_run"] is True


def test_concurrent_sync_is_rejected(env):
    from sportatlas_app.db.engine import advisory_lock

    settings, engine = env
    with advisory_lock(engine) as got:
        assert got
        assert sync(settings, engine, {"new_snapshot"})[0] == 3
    assert cur(engine)["latest_active_label"] == "2025-06-20"


def test_recheck_detects_a_silent_edit_and_bulk_modes_need_confirmation(env):
    from sportatlas_app.etl.cli import build_parser, cmd_sync

    settings, engine = env
    args = build_parser().parse_args(["sync", "--mode", "recheck"])
    with pytest.raises(EtlError) as err:
        cmd_sync(settings, args)
    assert err.value.code == "bulk_download_not_confirmed"
    code, transport = sync(settings, engine, mode="recheck")
    assert code == 0 and transport.downloads >= BASE_ACTIVE  # everything is downloaded again and compared


def test_scheduler_refuses_to_run_when_disabled(env, monkeypatch, capsys):
    from datetime import datetime

    from sportatlas_app.etl.runtime import configure_logging
    from sportatlas_app.etl.scheduler import TZ, next_run, run_scheduler

    settings, _engine = env
    configure_logging("INFO")
    assert run_scheduler(settings) == 0
    assert "disabled" in capsys.readouterr().out
    now = datetime(2026, 12, 8, 2, 0, tzinfo=TZ)
    assert next_run(now, "03:00").isoformat().startswith("2026-12-08T03:00")
    assert next_run(now.replace(hour=4), "03:00").isoformat().startswith("2026-12-09T03:00")


def test_replay_quarantine_revalidates_without_the_network(fx_env):
    """A quarantined payload is re-checked from disk; a still-invalid file stays out and nothing is downloaded."""
    settings, engine = fx_env()
    assert bootstrap(settings, engine, {"unreviewed"})[0] == 2
    first = cur(engine)
    code, transport = sync(settings, engine, {"unreviewed"}, replay_quarantine=True)
    assert transport.request_count == 0 and transport.downloads == 0
    assert code in (0, 2) and cur(engine)["revision_id"] == first["revision_id"]
    with engine.connect() as conn:
        status = conn.execute(
            text(
                "SELECT validation_status FROM core.source_resource sr JOIN core.revision r USING (revision_id) "
                "WHERE r.is_current AND sr.resource_id = '900050'"
            )
        ).scalar()
    assert status == "quarantined"
