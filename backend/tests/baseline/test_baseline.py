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
