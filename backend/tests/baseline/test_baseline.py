"""Control values of the analysis on the real baseline cache. Skipped when the cache is missing or differs."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
REAL_DATA = REPO / "data-analysis" / "data"
TABLES = REPO / "data-analysis" / "reports" / "tables"
EXPECTED = Path(__file__).with_name("baseline_expected.json")

pytestmark = pytest.mark.baseline


@pytest.fixture(scope="module")
def baseline_bundle_dir():
    from sportatlas_app.config import load_settings
    from sportatlas_app.etl.baseline import baseline_bundle
    from sportatlas_app.etl.runtime import configure_logging, prepare_environment

    if not (REAL_DATA / "raw" / "private" / "egov" / "state" / "sync_state.json").exists():
        pytest.skip("the local raw cache is missing: baseline checks need the analysed resource set")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SPORTATLAS_DATA_DIR", str(REAL_DATA))
        mp.setenv("BOOTSTRAP_SOURCE", "portal")
        for key in ("SPORTATLAS_REPORTS_DIR", "SPORTATLAS_PROCESSED_DIR", "SPORTATLAS_PIN_MANIFEST"):
            mp.delenv(key, raising=False)
        settings = load_settings()
        configure_logging("WARNING")
        prepare_environment(settings)
        info = baseline_bundle(settings, TABLES)
        if info is None:
            pytest.skip("the local cache does not hold the baseline resources with the same hashes")
        yield info.path
    os.environ.pop("SPORTATLAS_REPORTS_DIR", None)


def test_baseline_control_values(baseline_bundle_dir):
    from sportatlas_app.etl.baseline import compare_controls, compute_controls

    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    results = compare_controls(compute_controls(baseline_bundle_dir), expected, TABLES)
    failed = [f"{name}: {detail}" for name, ok, detail in results if not ok]
    assert not failed, "\n".join(failed)
    assert len(results) >= 30


def test_baseline_through_the_api(baseline_bundle_dir, env_factory):
    """The same control values, this time through SQL and the HTTP API (API, UI and CSV share these numbers)."""
    import csv
    import io

    from sportatlas_app.etl.publish import publish_bundle
    from tests.conftest import ApiEnv

    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    settings, engine = env_factory.make(BOOTSTRAP_SOURCE="portal")
    publish_bundle(engine, baseline_bundle_dir, 5)
    env = ApiEnv(settings, engine)
    lat, geo, ch, dele = expected["latest"], expected["geography_latest"], expected["change"], expected["deletions"]

    snaps = env.ok("/snapshots")["data"]
    assert len(snaps["active"]) == expected["counts"]["active_snapshots"]
    assert len(snaps["deleted"]) == expected["counts"]["deletion_lists"]
    assert len(snaps["excluded_resources"]) == expected["counts"]["quarantined_or_excluded"]
    ov = env.ok("/overview")
    k = ov["data"]["kpis"]
    assert ov["snapshot"]["label"] == lat["label"]
    assert (k["registrations"], k["entities"], k["diversity"], k["federations"]) == (
        lat["registrations"],
        lat["entities"],
        lat["categories"],
        lat["federations"],
    )
    assert (k["districts_total"], k["municipalities_total"], k["reach_municipalities"], k["municipalities_without"]) == (
        geo["districts"],
        geo["municipalities_total"],
        geo["municipalities_with"],
        geo["municipalities_without"],
    )
    assert k["unknown_municipality_records"] == geo["unknown_geography"]
    one = env.ok("/regions", level="municipality", metric="diversity")
    assert sum(1 for r in one["data"] if r["value"] == 1) == geo["municipalities_one_category"]
    regs = env.ok("/regions", level="municipality")
    cap = next(r for r in regs["data"] if r["code"] == geo["capital_municipality"]["code"])
    assert cap["value"] == geo["capital_municipality"]["registrations"]
    assert sum(1 for r in regs["data"] if r["status"] == "zero") == geo["municipalities_without"]

    change = env.ok("/regions", level="municipality", snapshot=ch["a"], b=ch["b"])["totals"]
    assert (change["a"], change["b"], change["delta"], round(change["delta_pct"], 2)) == (
        ch["registrations_a"],
        ch["registrations_b"],
        ch["delta"],
        ch["delta_pct"],
    )
    assert (change["units_with_value"], change["units_with_value_b"]) == (ch["municipalities_a"], ch["municipalities_b"])
    years = {
        p["period"]: p for p in env.ok("/history", metric="registrations", granularity="year")["data"]["series"][0]["points"]
    }
    assert years["2023"]["value"] is None and years["2024"]["value"] is None and years["2022"]["label"] == ch["a"]

    d = env.ok("/events", type="deletions")["data"]["totals"]
    assert (d["all_unique"], d["in_latest_list"], d["reliable_date"]) == (
        dele["unique"],
        dele["in_latest_list"],
        dele["reliable_date"],
    )

    def table(name):
        with open(TABLES / name, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    want = {
        (r["from_label"], r["to_label"]): tuple(int(r[c]) for c in ("appeared", "disappeared", "changed", "unchanged"))
        for r in table("snapshot_transitions.csv")
    }
    got = {
        (t["a"]["label"], t["b"]["label"]): (t["appeared"], t["disappeared"], t["changed"], t["unchanged"])
        for t in env.ok("/transitions/consecutive")["data"]
    }
    assert got == want
    series = {p["label"]: p["value"] for p in ov["data"]["history"]["series"][0]["points"]}
    ent = {p["label"]: p["value"] for p in env.ok("/history", metric="entities")["data"]["series"][0]["points"]}
    for r in table("snapshot_summary.csv"):
        assert series[r["snapshot_label"]] == int(r["registry_records"])
        assert ent[r["snapshot_label"]] == int(r["legal_entities_distinct"])
    months = {
        p["period"]: p["value"]
        for p in env.ok("/events", type="registrations", granularity="month", **{"from": "2019-01"})["data"]["points"]
    }
    for r in table("registration_event_summary.csv"):
        assert months.get(r["month"], 0) == int(r["registrations_observed_in_any_snapshot"]), r["month"]
    dmonths = {p["period"]: p["value"] for p in env.ok("/events", type="deletions", granularity="month")["data"]["points"]}
    for r in table("deletion_event_summary.csv"):
        assert dmonths.get(r["month"], 0) == int(r["deletion_records_dated"]), r["month"]
    # CSV carries the same numbers as JSON on the real data as well (AC-11)
    rows = list(
        csv.DictReader(io.StringIO(env.get("/export/regions.csv", level="municipality").content.decode("utf-8-sig"), newline=""))
    )
    assert sum(int(r["value"]) for r in rows) == lat["registrations"]
    env.api_engine.dispose()
