"""Ingestion scenarios required by the spec (section 11), run against a fake transport."""
import json

from conftest import ACTIVE_HEADER, synthetic_active_row, to_csv_bytes
from sportatlas.sync import DownloadResult, Store, TransportError, run_sync


class FakeTransport:
    def __init__(self):
        self.resources = []  # listing
        self.bodies = {}  # resource id -> bytes | Exception | DownloadResult
        self.total = None
        self.fail_listing = False
        self.downloads = 0

    def add(self, rid, title, body, updated_at="2026-01-01 10:00:00"):
        self.resources = [r for r in self.resources if r["id"] != rid]
        self.resources.append({"id": rid, "uri": f"uri-{rid}", "name": title, "updated_at": updated_at, "version": "1"})
        self.bodies[rid] = body

    def list_resources(self):
        if self.fail_listing:
            raise TransportError("503")
        return list(self.resources), (self.total if self.total is not None else len(self.resources))

    def download(self, resource):
        self.downloads += 1
        body = self.bodies[resource["id"]]
        if isinstance(body, Exception):
            raise body
        if isinstance(body, DownloadResult):
            return body
        return DownloadResult(200, "text/csv;charset=UTF-8", body, {}, url="fake://" + resource["uri"])


def files_in(store):
    return sorted(str(p.relative_to(store.root)) for p in (store.root / "resources").rglob("*.csv"))


def test_new_resource_is_accepted(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    rep = run_sync(t, store, now="2026-02-02T00:00:00Z")
    assert rep["status"] == "ok" and rep["new_resources"] == ["1"] and len(rep["new_versions"]) == 1
    state = store.load_state()
    assert state["latest_snapshot_date"] == "2026-02-01"
    assert state["last_checked_at"] == state["last_successful_sync_at"] == "2026-02-02T00:00:00Z"
    assert state["resources"]["1"]["versions"][0]["n_rows"] == 5


def test_rerun_is_idempotent(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store, now="2026-02-02T00:00:00Z")
    before = files_in(store)
    for mode in ("incremental", "backfill", "recheck"):
        rep = run_sync(t, store, mode=mode, now="2026-02-03T00:00:00Z")
        assert rep["new_versions"] == [] and rep["new_resources"] == []
    assert files_in(store) == before
    assert len(store.load_state()["resources"]["1"]["versions"]) == 1


def test_incremental_skips_unchanged_metadata(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store)
    t.downloads = 0
    run_sync(t, store, mode="incremental")
    assert t.downloads == 0


def test_same_id_changed_hash_keeps_history(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store, now="2026-02-02T00:00:00Z")
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(6), updated_at="2026-02-05 09:00:00")
    rep = run_sync(t, store, now="2026-02-06T00:00:00Z")
    versions = store.load_state()["resources"]["1"]["versions"]
    assert len(rep["new_versions"]) == 1 and len(versions) == 2
    assert versions[0]["sha256"] != versions[1]["sha256"]
    assert len(files_in(store)) == 2  # the first content version is still on disk


def test_silent_edit_detected_only_by_recheck(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store)
    t.bodies[1] = active_csv(6)  # content changed, metadata identical
    assert run_sync(t, store, mode="incremental")["new_versions"] == []
    assert len(run_sync(t, store, mode="recheck")["new_versions"]) == 1


def test_missing_required_columns_is_quarantined(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store, now="2026-02-02T00:00:00Z")
    bad_header = [c for c in ACTIVE_HEADER if c != "ЕИК"]
    bad = to_csv_bytes(bad_header, [[v for c, v in zip(ACTIVE_HEADER, synthetic_active_row(1)) if c != "ЕИК"]])
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", bad, updated_at="2026-03-01 00:00:00")
    rep = run_sync(t, store, now="2026-03-02T00:00:00Z")
    state = store.load_state()
    assert rep["status"] == "partial" and rep["quarantined"][0]["errors"][0].startswith("missing_required_columns")
    assert len(state["resources"]["1"]["versions"]) == 1  # last valid version not replaced
    assert state["last_successful_sync_at"] == "2026-02-02T00:00:00Z"
    assert state["last_checked_at"] == "2026-03-02T00:00:00Z"
    assert list((tmp_path / "quarantine").rglob("*.bin"))


def test_html_error_page_and_broken_csv_are_rejected(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", b"<!DOCTYPE html><html><body>Error</body></html>")
    t.add(2, "Регистър на спортните клубове - към 01.03.2026", active_csv(3)[:-40] + b'"unterminated')
    t.add(3, "Регистър на спортните клубове - към 01.04.2026", DownloadResult(500, "text/html", b"oops"))
    rep = run_sync(t, store)
    errors = {q["resource_id"]: q["errors"] for q in rep["quarantined"]}
    assert errors["1"] == ["html_instead_of_csv"]
    assert errors["2"][0].startswith(("unparseable_csv", "rows_with_wrong_field_count"))
    assert errors["3"] == ["http_status_500"]
    assert files_in(store) == []
    assert store.load_state()["last_successful_sync_at"] is None


def test_temporary_unavailability(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store, now="2026-02-02T00:00:00Z")
    t.fail_listing = True
    rep = run_sync(t, store, now="2026-02-03T00:00:00Z")
    state = store.load_state()
    assert rep["status"] == "source_unavailable"
    assert state["last_checked_at"] == "2026-02-03T00:00:00Z"
    assert state["last_successful_sync_at"] == "2026-02-02T00:00:00Z"
    # a failing download is retried on the next run because no valid version was recorded
    t.fail_listing = False
    t.add(2, "Заличени спортни клубове - към 01.02.2026", TransportError("timeout"))
    assert run_sync(t, store, now="2026-02-04T00:00:00Z")["status"] == "partial"
    deleted = to_csv_bytes(
        ["Регистрационен № на СК", "Дата заличаване", "Наименование на СК"], [["900-001", "2026/01/01", "СК Синтетичен"]]
    )
    t.bodies[2] = deleted
    rep = run_sync(t, store, now="2026-02-05T00:00:00Z")
    assert rep["status"] == "ok" and [v["resource_id"] for v in rep["new_versions"]] == ["2"]


def test_duplicate_content_under_new_id_is_flagged(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    t.add(2, "Регистър на спортните клубове - към 01.03.2026", active_csv(5))
    rep = run_sync(t, store)
    assert rep["duplicates"] == [{"resource_id": "2", "duplicate_of": "1"}]
    assert store.load_state()["resources"]["2"]["versions"][0]["duplicate_of"] == "1"


def test_incomplete_or_duplicated_listing_aborts(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    run_sync(t, store, now="2026-02-02T00:00:00Z")
    snapshot = json.dumps(store.load_state()["resources"], sort_keys=True)
    t.total = 3  # API claims 3 resources but returns 1
    rep = run_sync(t, store, now="2026-02-03T00:00:00Z")
    assert rep["status"] == "incomplete_listing"
    t.total = None
    t.resources.append(dict(t.resources[0]))  # the same page returned twice
    assert run_sync(t, store, now="2026-02-04T00:00:00Z")["status"] == "incomplete_listing"
    state = store.load_state()
    assert json.dumps(state["resources"], sort_keys=True) == snapshot
    assert state["last_successful_sync_at"] == "2026-02-02T00:00:00Z"


def test_suspicious_row_drop_keeps_previous_version(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(100))
    run_sync(t, store)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(10), updated_at="2026-02-09 00:00:00")
    rep = run_sync(t, store)
    assert rep["quarantined"] and rep["quarantined"][0]["errors"][0].startswith("row_count_drop")
    assert store.load_state()["resources"]["1"]["versions"][-1]["n_rows"] == 100


def test_vanished_resource_is_kept(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Регистър на спортните клубове - към 01.02.2026", active_csv(5))
    t.add(2, "Регистър на спортните клубове - към 01.03.2026", active_csv(6))
    run_sync(t, store)
    t.resources = [r for r in t.resources if r["id"] != 1]
    rep = run_sync(t, store, now="2026-04-01T00:00:00Z")
    state = store.load_state()
    assert rep["vanished"] == ["1"] and state["resources"]["1"]["vanished_at"] == "2026-04-01T00:00:00Z"
    assert len(files_in(store)) == 2


def test_double_bom_header_is_accepted_and_flagged(tmp_path, active_csv):
    t, store = FakeTransport(), Store(tmp_path)
    body = active_csv(3)
    assert body.startswith(b'\xef\xbb\xbf"')
    # observed in 2019-2022 files: file BOM, then a second BOM inside the first quoted header cell
    body = b'\xef\xbb\xbf"\xef\xbb\xbf' + body[4:]
    t.add(1, "Регистър на спортните клубове - 07.2019", body)
    rep = run_sync(t, store)
    assert rep["status"] == "ok"
    assert store.load_state()["resources"]["1"]["versions"][0]["extra_bom_in_header"] is True


def test_mislabelled_content_is_quarantined_then_replay_keeps_it_out(tmp_path, active_csv):
    from sportatlas.sync import QuarantineReplayTransport

    t, store = FakeTransport(), Store(tmp_path)
    t.add(1, "Заличени спортни клубове - към 23.04.2025", active_csv(4))  # active content, 'deleted' title
    rep = run_sync(t, store, now="2026-01-01T00:00:00Z")
    assert "content_matches_other_type:active_snapshot" in rep["quarantined"][0]["errors"]
    replay = QuarantineReplayTransport(store, t.resources, 1)
    rep2 = run_sync(replay, store, mode="backfill", now="2026-01-02T00:00:00Z")
    assert rep2["new_versions"] == [] and len(rep2["quarantined"]) == 1
    assert files_in(store) == []
