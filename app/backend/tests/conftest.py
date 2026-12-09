"""Shared test fixtures. All data is synthetic; no real registry rows are used."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(scope="session")
def built_dir(tmp_path_factory):
    from fixtures.builder import build_fixture_data_dir

    return build_fixture_data_dir(tmp_path_factory.mktemp("fixture") / "data")


@pytest.fixture
def fixture_dir(built_dir, tmp_path):
    """A private, writable copy of the session fixture data directory."""
    target = tmp_path / "data"
    shutil.copytree(built_dir, target)
    return target


@pytest.fixture
def settings_for():
    from sportatlas_app.config import Settings

    return lambda d: Settings(data_dir=Path(d), sync_enabled=False)
