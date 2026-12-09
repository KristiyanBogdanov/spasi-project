"""Shared test fixtures. All data is synthetic; no real registry rows are used."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture
def fixture_dir(tmp_path):
    from fixtures.builder import build_fixture_data_dir

    return build_fixture_data_dir(tmp_path / "data")
