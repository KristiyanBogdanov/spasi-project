"""Bootstrap with an injected transport: clean start, restart, interruption, failures (AC-13, AC-16)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from sportatlas_app.etl.bootstrap import run_bootstrap
from sportatlas_app.etl.fixture_source import BASE_ACTIVE, BASE_DELETED, FixtureTransport
from sportatlas_app.etl.publish import current_revision, get_state
from sportatlas_app.etl.runtime import EtlError
from tests.etl.helpers import bootstrap

ALL_RESOURCES = BASE_ACTIVE + BASE_DELETED + 1


def state(engine):
    with engine.connect() as conn:
        return current_revision(conn), get_state(conn, "bootstrap", {})


def resource_status(engine, rid: str):
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT validation_status, reason_code FROM core.source_resource sr JOIN core.revision r "
                "USING (revision_id) WHERE r.is_current AND sr.resource_id = :r"
            ),
            {"r": rid},
        ).first()


def test_clean_start_publishes_and_records_progress(fx_env):
    settings, engine = fx_env()
    code, transport = bootstrap(settings, engine)
    assert code == 0
    cur, boot = state(engine)
    assert cur and cur["data_mode"] == "fixture" and not cur["degraded"]
    assert boot["state"] == "completed" and boot["completed_at"] and boot["revision_id"] == cur["revision_id"]
    assert transport.downloads == ALL_RESOURCES
    # one request for the dataset, one for the terms, one listing, one per resource - no second listing
    assert transport.request_count == 3 + ALL_RESOURCES and transport.list_calls == 1
    with engine.connect() as conn:
        run = conn.execute(text("SELECT kind, status, steps FROM ops.sync_run ORDER BY run_id DESC LIMIT 1")).first()
        assert run.kind == "bootstrap" and run.status == "ok"
        assert [s["step"] for s in run.steps] == [
            "reference",
            "discover",
            "registry",
            "pipeline",
            "bundle",
            "publish",
            "catalog",
            "finalize",
        ]
        assert all(s["state"] == "ok" for s in run.steps)
        assert conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar() == 0
    status, reason = resource_status(engine, "900050")
    assert status == "reviewed_exclusion" and reason == "content_matches_other_type"


def test_second_start_skips_without_any_request(fx_env):
    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    first, _ = state(engine)
    code, transport = bootstrap(settings, engine)
    assert code == 0
    assert transport.request_count == 0 and transport.downloads == 0
    assert state(engine)[0]["revision_id"] == first["revision_id"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ops.sync_run")).scalar() == 1  # the skipped start adds no run


def test_interrupted_download_resumes_and_downloads_only_the_rest(fx_env):
    settings, engine = fx_env()
    with pytest.raises(KeyboardInterrupt):
        bootstrap(settings, engine, {"interrupt_after:4"})
    cur, boot = state(engine)
    assert cur is None and boot["state"] == "interrupted" and boot["step"] == "registry"
    accepted = list((settings.egov_raw / "resources").glob("*/*.csv"))
    assert len(accepted) == 4  # every file accepted before the interruption is on disk
    assert not list(settings.egov_raw.rglob("*.tmp"))  # no partial file is ever left as accepted
    code, transport = bootstrap(settings, engine)
    assert code == 0
    assert transport.downloads == ALL_RESOURCES - 4
    assert state(engine)[1]["state"] == "completed"


def test_source_unavailable_changes_nothing_and_recovers(fx_env):
    settings, engine = fx_env()
    with pytest.raises(EtlError) as err:
        bootstrap(settings, engine, {"source_down"})
    assert err.value.code == "source_unavailable" and "re-run" in err.value.hint
    cur, boot = state(engine)
    assert cur is None and boot["state"] == "failed" and boot["error_code"] == "source_unavailable"
    assert bootstrap(settings, engine)[0] == 0
    # with a published revision a later outage leaves it in place
    first = state(engine)[0]["revision_id"]
    with pytest.raises(EtlError):
        bootstrap(settings, engine, {"source_down"}, force=True)
    assert state(engine)[0]["revision_id"] == first


def test_incomplete_pagination_never_changes_accepted_data(fx_env):
    settings, engine = fx_env()
    with pytest.raises(EtlError) as err:
        bootstrap(settings, engine, {"incomplete_listing"})
    assert err.value.code == "incomplete_listing"
    assert not (settings.egov_raw / "state" / "discovery.json").exists()
    assert not list((settings.egov_raw / "resources").glob("*/*.csv")) if (settings.egov_raw / "resources").exists() else True
    assert state(engine)[0] is None


def test_failed_download_blocks_publication_unless_partial_is_allowed(fx_env):
    settings, engine = fx_env()
    code, _ = bootstrap(settings, engine, {"fail_download:900003"})
    assert code == 2
    cur, boot = state(engine)
    assert cur is None and boot["state"] == "incomplete"
    assert boot["missing"] == [{"resource_id": "900003", "reason_code": "transport"}]
    assert "BOOTSTRAP_ALLOW_PARTIAL" in boot["message"] and "900003" in boot["message"]
    code, _ = bootstrap(settings, engine, {"fail_download:900003"}, allow_partial=True)
    assert code == 2
    cur, boot = state(engine)
    assert cur and cur["degraded"] and boot["state"] == "completed" and boot["degraded"]
    assert resource_status(engine, "900003") == ("pending", "transport")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.snapshot WHERE kind = 'active'")).scalar() == BASE_ACTIVE - 1


def test_html_instead_of_csv_is_pending_not_published(fx_env):
    settings, engine = fx_env()
    code, _ = bootstrap(settings, engine, {"html_resource"})
    assert code == 2 and state(engine)[0] is None
    assert state(engine)[1]["missing"] == [{"resource_id": "900061", "reason_code": "html_instead_of_csv"}]


@pytest.mark.parametrize(
    "scenario,rid,reason",
    [
        ("truncated_resource", "900062", "unparseable_csv"),
        ("schema_change_resource", "900063", "missing_required_columns"),
        ("wrong_type_resource", "900064", "missing_required_columns"),
        ("row_drop_resource", "900065", "row_drop_vs_previous_snapshot"),
    ],
)
def test_invalid_resource_is_excluded_and_the_rest_is_published_degraded(fx_env, scenario, rid, reason):
    settings, engine = fx_env()
    code, _ = bootstrap(settings, engine, {scenario})
    assert code == 2
    cur, boot = state(engine)
    assert cur and cur["degraded"] and cur["latest_active_label"] == "2025-06-20"
    assert resource_status(engine, rid) == ("quarantined", reason)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.snapshot WHERE kind = 'active'")).scalar() == BASE_ACTIVE
        warnings = conn.execute(text("SELECT warnings FROM core.revision WHERE is_current")).scalar()
    assert {"code": "resource_excluded", "detail": f"{rid}:{reason}"} in warnings


def test_unreviewed_wrong_file_degrades_and_review_restores(fx_env):
    settings, engine = fx_env()
    code, _ = bootstrap(settings, engine, {"unreviewed"})
    assert code == 2 and state(engine)[0]["degraded"]
    assert resource_status(engine, "900050")[0] == "quarantined"
    first = state(engine)[0]["revision_id"]
    # the payload is reviewed afterwards: recognised from the quarantine, no new download of it
    code, transport = bootstrap(settings, engine, force=True)
    assert code == 0 and transport.downloads == 0
    cur, _ = state(engine)
    assert not cur["degraded"] and cur["revision_id"] != first
    assert resource_status(engine, "900050")[0] == "reviewed_exclusion"


def test_parallel_run_is_rejected(fx_env):
    from sportatlas_app.db.engine import advisory_lock

    settings, engine = fx_env()
    with advisory_lock(engine) as got:
        assert got
        assert run_bootstrap(settings, engine=engine, transport=FixtureTransport()) == 3
    assert state(engine)[0] is None


def test_offline_mode(fx_env):
    settings, engine = fx_env()
    with pytest.raises(EtlError) as err:
        bootstrap(settings, engine, offline=True)
    assert err.value.code in ("cache_empty", "reference_missing")
    assert bootstrap(settings, engine)[0] == 0
    code, transport = bootstrap(settings, engine, offline=True, force=True)
    assert code == 0 and transport.request_count == 0


def test_catalog_flag_is_applied_on_every_start(fx_env, monkeypatch):
    from tests.conftest import reload_settings

    settings, engine = fx_env(CATALOG_ENABLED="true")
    assert bootstrap(settings, engine)[0] == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar() > 0
    off = reload_settings(monkeypatch, CATALOG_ENABLED="false")
    code, transport = bootstrap(off, engine)  # already completed: skipped, but the flag is honoured
    assert code == 0 and transport.request_count == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar() == 0


def test_invalid_configuration_stops_at_start(monkeypatch):
    from sportatlas_app.config import ConfigError, load_settings

    monkeypatch.setenv("HTTP_MIN_INTERVAL_S", "0.2")
    with pytest.raises(ConfigError, match="at least 1.0"):
        load_settings()
    monkeypatch.setenv("HTTP_MIN_INTERVAL_S", "1.0")
    monkeypatch.setenv("CATALOG_ENABLED", "maybe")
    with pytest.raises(ConfigError, match="CATALOG_ENABLED"):
        load_settings()


def test_fixture_and_portal_data_never_share_a_directory(fx_env, monkeypatch):
    """A synthetic run refuses a directory with real data, and the reverse - nothing is mixed or overwritten."""
    from tests.conftest import reload_settings

    settings, engine = fx_env()
    assert bootstrap(settings, engine)[0] == 0
    portal = reload_settings(monkeypatch, BOOTSTRAP_SOURCE="portal", BOOTSTRAP_OFFLINE="true")
    with pytest.raises(EtlError) as err:
        run_bootstrap(portal, engine=engine, offline=True, force=True)
    assert err.value.code == "data_dir_mode_mismatch" and "separate directory" in err.value.hint
    assert state(engine)[0]["data_mode"] == "fixture"
    # a directory that already holds a real cache (no marker yet) is recognised as portal data
    (settings.state_dir / "data_mode").unlink()
    with pytest.raises(EtlError) as err:
        run_bootstrap(portal, engine=engine, offline=True, force=True)
    assert err.value.code != "data_dir_mode_mismatch"  # now it IS treated as portal data (and fails later, offline)
