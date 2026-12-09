"""ETL on synthetic fixtures (spec §15.1)."""
import sqlite3

import pytest

from fixtures import synthetic
from sportatlas_app import db
from sportatlas_app.etl import orchestrate, privacy
from sportatlas_app.etl.parse import parse_deletions, parse_main


def q(path, sql, *args):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def test_header_variants_and_dates():
    mains, dels, _ = synthetic.generate()
    old = parse_main(mains[0].body)  # 16 columns, double BOM, DD.MM.YYYY
    jan = parse_main(mains[synthetic.MAIN_LABELS.index("2025-01")].body)  # DD-MM-YY
    new = parse_main(mains[-1].body)  # YYYY/MM/DD
    for p in (old, jan, new):
        assert list(p.rows.columns)[:3] == ["row_no", "registration_no", "regno_valid"]
        assert p.rows["registration_date"].str.match(r"^\d{4}-\d{2}-\d{2}$").all()
        assert p.rows["club_name"].str.startswith("СК").all()
    d = parse_deletions(dels[0].body)
    assert set(d["reason_category"]) <= {"membership_terminated_by_federation", "minister_order", "expelled_by_federation"}
    assert "deletion_reason" not in d.columns


def test_totals_flows_and_labels(built_dir):
    path = built_dir / "sportatlas.sqlite"
    _, _, expect = synthetic.generate()
    (clubs,) = q(path, "SELECT clubs FROM version_totals ORDER BY version_id DESC LIMIT 1")[0]
    assert clubs == expect["latest_clubs"]
    rows = q(path, "SELECT v.label, t.clubs, t.added, t.removed FROM version_totals t JOIN versions v ON v.id = t.version_id ORDER BY v.as_of")
    regsets = expect["regsets"]
    labels = [r[0] for r in rows]
    assert rows[0][2] == rows[0][1] and rows[0][3] == 0  # first version: added = all, removed = 0
    for k in range(1, len(rows)):
        prev, cur = regsets[labels[k - 1]], regsets[labels[k]]
        assert rows[k][2] == len(cur - prev) and rows[k][3] == len(prev - cur)
        assert len(cur) == len(prev) + rows[k][2] - rows[k][3]
    # renamed sport label is canonical in all versions
    names = {r[0] for r in q(path, "SELECT name FROM sports")}
    assert "тенис" not in names and "тенис, падел, пикълбол" in names
    early = q(path, """SELECT DISTINCT s.name FROM club_rows c JOIN sports s ON s.id = c.sport_id
                       WHERE c.prefix = '105' AND c.version_id = (SELECT MIN(id) FROM versions WHERE label >= '2020-12')""")
    assert early == [("тенис, падел, пикълбол",)]
    (short,) = q(path, "SELECT short_name FROM sports WHERE name = 'тенис, падел, пикълбол'")[0]
    assert short == "тенис, падел"
    (fshort,) = q(path, "SELECT short_name FROM federations WHERE name LIKE 'Българска национална федерация%'")[0]
    assert fshort.startswith("БНФ ")


def test_invalid_registration_number_is_kept_but_not_in_flows(built_dir):
    path = built_dir / "sportatlas.sqlite"
    (n_invalid,) = q(path, "SELECT COUNT(*) FROM club_rows c JOIN versions v ON v.id = c.version_id WHERE v.label = '2022-04' AND regno_valid = 0")[0]
    assert n_invalid == 1
    _, _, expect = synthetic.generate()
    (clubs,) = q(path, "SELECT t.clubs FROM version_totals t JOIN versions v ON v.id = t.version_id WHERE v.label = '2022-04'")[0]
    assert clubs == len(expect["regsets"]["2022-04"]) + 1


def test_eik_counted_then_dropped(built_dir):
    path = built_dir / "sportatlas.sqlite"
    mains, _, _ = synthetic.generate()
    cols = {c for t in privacy.ALLOWED_COLUMNS for c in [r[1] for r in q(path, f'PRAGMA table_info("{t}")')]}
    assert "eik" not in cols
    blob = path.read_bytes()
    latest = parse_main(mains[-1].body)
    import csv
    import io

    reader = csv.reader(io.StringIO(mains[-1].body.decode("utf-8-sig")))
    header = next(reader)
    eiks = {row[header.index("ЕИК")] for row in reader}
    assert all(e.encode() not in blob for e in eiks)
    (legal,) = q(path, "SELECT legal_entities FROM versions ORDER BY as_of DESC LIMIT 1")[0]
    assert legal == latest.legal_entities
    assert legal < len(latest.rows)  # the synthetic data has one legal entity with two registrations


def test_privacy_scan_and_no_personal_values(built_dir):
    path = built_dir / "sportatlas.sqlite"
    conn = db.connect_ro(path)
    try:
        assert privacy.check_connection(conn) == []
    finally:
        conn.close()
    blob = path.read_bytes().decode("utf-8", errors="ignore")
    for needle in ("Синтетично Лице", "example.invalid", "ул. Измислена", "0887 000", "Заповед №", "Изключен от"):
        assert needle not in blob


def test_deletion_records_deduplicated(built_dir):
    path = built_dir / "sportatlas.sqlite"
    _, dels, expect = synthetic.generate()
    (n,) = q(path, "SELECT COUNT(*) FROM deletion_records")[0]
    assert n == expect["gone"]  # the second (cumulative) list repeats the first
    cats = {r[0] for r in q(path, "SELECT DISTINCT reason_category FROM deletion_records")}
    assert cats <= {"membership_terminated_by_federation", "minister_order", "expelled_by_federation"}
    first = {r[0] for r in q(path, "SELECT DISTINCT first_list_label FROM deletion_records")}
    assert first <= set(synthetic.DELETION_LABELS)


def test_privacy_finding_blocks_build_and_keeps_live(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    before = db.get_meta(db.connect_ro(s.db_path))["build_id"]
    mains, dels, _ = synthetic.generate()
    bad = synthetic.Resource("5000", "Регистър на спортните клубове - към 01.12.2026",
                             mains[-1].body.replace("СК „Синтетичен 1“".encode(), "СК leak@example.org".encode()))
    run = orchestrate.daily_check(s, transport=synthetic.MockTransport(mains + dels + [bad]))
    assert run["status"] == "failed" and run["reason_code"] == "privacy_check_failed"
    conn = db.connect_ro(s.db_path)
    meta = db.get_meta(conn)
    assert meta["build_id"] == before
    assert conn.execute("SELECT reason_code FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()[0] == "privacy_check_failed"
    conn.close()
    assert not s.db_new_path.exists()


def test_incremental_sync_downloads_only_new(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    mains, dels, _ = synthetic.generate()
    newer = synthetic.Resource("5002", "Регистър на спортните клубове - към 01.12.2026", mains[-1].body)
    t = synthetic.MockTransport(mains + dels + [newer])
    run = orchestrate.daily_check(s, transport=t)
    assert t.downloads == ["5002"]
    assert run["published"] == 1 and run["accepted"] == 1
    labels = [r[0] for r in q(s.db_path, "SELECT label FROM versions ORDER BY as_of")]
    assert labels[-1] == "2026-12-01"
    # the next check finds nothing new and only touches last_checked_at
    build = db.get_meta(db.connect_ro(s.db_path))["build_id"]
    t2 = synthetic.MockTransport(mains + dels + [newer])
    run2 = orchestrate.daily_check(s, transport=t2)
    assert t2.downloads == [] and t2.requests == 3 and run2["published"] == 0
    assert db.get_meta(db.connect_ro(s.db_path))["build_id"] == build


def test_changed_metadata_with_same_content_is_not_republished(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    mains, dels, _ = synthetic.generate()
    mains[-1].updated_at = "2026-11-30 10:00:00"
    t = synthetic.MockTransport(mains + dels)
    run = orchestrate.daily_check(s, transport=t)
    assert t.downloads == [mains[-1].id] and run["published"] == 0


def test_listing_incomplete_changes_nothing(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    mains, dels, _ = synthetic.generate()

    class Short(synthetic.MockTransport):
        def list_resources(self):
            items, total = super().list_resources()
            return items[:-1], total

    before = db.get_meta(db.connect_ro(s.db_path))["build_id"]
    run = orchestrate.daily_check(s, transport=Short(mains + dels))
    assert run["reason_code"] == "listing_incomplete"
    assert db.get_meta(db.connect_ro(s.db_path))["build_id"] == before


def test_bootstrap_resumes_after_interruption(tmp_path, settings_for):
    from fixtures.builder import write_reference

    s = settings_for(tmp_path / "data")
    s.ensure_dirs()
    write_reference(s)
    mains, dels, _ = synthetic.generate()
    t1 = synthetic.MockTransport(mains + dels, fail_after=4)
    assert orchestrate.bootstrap(s, transport=t1, verify_pins=False) is False
    assert not s.db_path.exists()
    t2 = synthetic.MockTransport(mains + dels)
    assert orchestrate.bootstrap(s, transport=t2, verify_pins=False) is True
    assert len(t2.downloads) == len(mains) + len(dels) - 4
    assert set(t1.downloads).isdisjoint(t2.downloads)
    assert not any(s.work_dir.iterdir())  # downloads deleted after publishing


def test_big_row_drop_excludes_newest(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    mains, dels, _ = synthetic.generate()
    text = mains[-1].body.decode("utf-8-sig").split("\r\n")
    tiny = ("﻿" + "\r\n".join(text[:20]) + "\r\n").encode("utf-8")
    t = synthetic.MockTransport(mains + dels + [synthetic.Resource("5004", "Регистър на спортните клубове - към 01.12.2026", tiny)])
    orchestrate.daily_check(s, transport=t)
    labels = [r[0] for r in q(s.db_path, "SELECT label FROM versions ORDER BY as_of")]
    assert labels[-1] == "2026-09-25"


def test_rebuild_from_stored_is_identical(fixture_dir, settings_for):
    s = settings_for(fixture_dir)
    sql = "SELECT version_id, clubs, sports, federations, municipalities_with_club, legal_entities, added, removed FROM version_totals ORDER BY 1"
    before = q(s.db_path, sql)
    agg_before = q(s.db_path, "SELECT * FROM agg_muni_sport ORDER BY 1, 2, 3")
    del_before = q(s.db_path, "SELECT registration_no, deletion_date, reason_category FROM deletion_records ORDER BY 1, 2")
    orchestrate.rebuild_from_stored(s)
    assert q(s.db_path, sql) == before
    assert q(s.db_path, "SELECT * FROM agg_muni_sport ORDER BY 1, 2, 3") == agg_before
    assert q(s.db_path, "SELECT registration_no, deletion_date, reason_category FROM deletion_records ORDER BY 1, 2") == del_before


def test_schema_is_allowlist(built_dir):
    path = built_dir / "sportatlas.sqlite"
    tables = {r[0] for r in q(path, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == set(privacy.ALLOWED_COLUMNS)
    for t, allowed in privacy.ALLOWED_COLUMNS.items():
        assert {r[1] for r in q(path, f'PRAGMA table_info("{t}")')} == allowed
    forbidden = privacy.forbidden_names()
    assert "eik" in forbidden and "phone" in forbidden and "club_name" not in forbidden


@pytest.mark.parametrize("value,expected", [("123456789", None), ("", None)])
def test_normalised_eik_rejects_invalid(value, expected):
    from sportatlas_app.etl.parse import normalised_eik

    assert normalised_eik(value) == expected


def test_deletion_sport_by_registration_number(built_dir):
    """FIX_SPEC_1 B2: number -> prefix -> raw label."""
    path = built_dir / "sportatlas.sqlite"
    _, _, expect = synthetic.generate()
    sport_of = lambda regno: q(path, """SELECT s.name, d.sport_raw FROM deletion_records d JOIN sports s ON s.id = d.sport_id
                                        WHERE d.registration_no = ?""", regno)
    # rule 1: the club's own sport although the deletion list states another label
    (name, raw), = sport_of(expect["first_gone"])
    assert raw == "грешен етикет" and name == expect["first_gone_sport"]
    # rule 2: placeholder number "101-000" -> the sport of prefix 101
    assert sport_of("101-000") == [("футбол", "футбол (стар етикет)")]
    # rule 3: unknown prefix -> the raw label becomes a sport (with no clubs)
    assert sport_of("999-001") == [("непознат спорт", "непознат спорт")]
    names = {r[0] for r in q(path, "SELECT name FROM sports")}
    assert "грешен етикет" not in names and "футбол (стар етикет)" not in names


def test_meta_etag_changes_after_a_check(fixture_dir, settings_for):
    """FIX_SPEC_1 B3: a "nothing new" check changes last_checked_at and therefore the ETag of /api/meta."""
    from fastapi.testclient import TestClient

    from sportatlas_app.api.app import create_app

    s = settings_for(fixture_dir)
    client = TestClient(create_app(s, start_background=False))
    before = client.get("/api/meta").headers["etag"]
    build_before = client.get("/api/overview").headers["etag"]
    mains, dels, _ = synthetic.generate()
    run = orchestrate.daily_check(s, transport=synthetic.MockTransport(mains + dels))
    assert run["published"] == 0
    after = client.get("/api/meta")
    assert after.headers["etag"] != before
    assert client.get("/api/meta", headers={"If-None-Match": before}).status_code == 200
    assert client.get("/api/overview").headers["etag"] == build_before  # the data did not change
