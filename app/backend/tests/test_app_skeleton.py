from fastapi.testclient import TestClient

from sportatlas_app.api.app import create_app
from sportatlas_app.config import Settings


def make_client(data_dir):
    return TestClient(create_app(Settings(data_dir=data_dir, sync_enabled=False), start_background=False))


def test_status_and_meta(fixture_dir):
    client = make_client(fixture_dir)
    st = client.get("/api/status").json()
    assert st["state"] == "ready"
    assert st["latest_version"] == "2026-09-25"
    r = client.get("/api/meta")
    assert r.status_code == 200
    m = r.json()
    assert m["default_v"] == "2026-09-25"
    assert m["default_b_for"]["2026-09-25"] == "2025-08-21"
    assert r.headers["etag"] == '"fixture-1"'
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/api/meta", headers={"If-None-Match": '"fixture-1"'}).status_code == 304


def test_not_ready_without_database(tmp_path):
    client = make_client(tmp_path / "empty")
    assert client.get("/api/status").json()["state"] == "bootstrapping"
    assert client.get("/api/meta").status_code == 503
