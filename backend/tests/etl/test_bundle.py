"""Bundle build and verification on synthetic raw files (structure, keys, privacy, determinism)."""

from __future__ import annotations

import json
import shutil
import uuid

import pytest
from sqlalchemy import create_engine

from sportatlas_app.etl import fixture_source as fx
from sportatlas_app.etl.bundle_verify import build_sensitive_index, official_reference_names, verify_bundle
from tests.conftest import OWNER_PW, make_settings
from tests.etl.helpers import bootstrap, current_bundle, failed, read_csv, tamper


@pytest.fixture(scope="module")
def built(pg_server, tmp_path_factory):
    """One fixture bootstrap shared by the read-only tests of this module."""
    from sportatlas_app.db.engine import owner_engine
    from sportatlas_app.etl.cli import cmd_db_migrate
    from sportatlas_app.etl.runtime import configure_logging, prepare_environment

    host, port = pg_server
    admin = create_engine(
        f"postgresql+psycopg://sportatlas_owner:{OWNER_PW}@{host}:{port}/postgres", isolation_level="AUTOCOMMIT"
    )
    name = f"t_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
    with pytest.MonkeyPatch.context() as mp:
        settings = make_settings(mp, pg_server, name, tmp_path_factory.mktemp("bundle") / "data", CATALOG_ENABLED="true")
        configure_logging("WARNING")
        prepare_environment(settings)
        cmd_db_migrate(settings, None)
        engine = owner_engine(settings)
        code, _ = bootstrap(settings, engine)
        assert code == 0
        bundle = current_bundle(settings)
        yield {
            "settings": settings,
            "engine": engine,
            "bundle": bundle,
            "index": build_sensitive_index(settings.egov_raw),
            "names": official_reference_names(settings.nsi_raw),
        }
        engine.dispose()
    with admin.connect() as conn:
        conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    admin.dispose()


def expected_counts(manifest):
    return {"districts": manifest["counts"]["districts"], "municipalities": manifest["counts"]["municipalities"]}


def verify(bundle, built, **kw):
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    return verify_bundle(bundle, built["index"], expected_counts=expected_counts(manifest), official_names=built["names"], **kw)


@pytest.fixture
def copy(built, tmp_path):
    target = tmp_path / "bundle"
    shutil.copytree(built["bundle"], target)
    return target


def test_bundle_matches_the_independent_truth(built):
    world = fx.World()
    fact = read_csv(built["bundle"] / "registration_fact.csv")
    snaps = {r["label"]: r for r in read_csv(built["bundle"] / "snapshot.csv") if r["kind"] == "active"}
    assert len(snaps) == fx.BASE_ACTIVE
    for k in range(fx.BASE_ACTIVE):
        label = fx.ACTIVE_VERSIONS[k][0]
        truth = world.truth(k)
        rows = [r for r in fact if r["snapshot_id"] == f"A_{label}"]
        assert len(rows) == len(truth) == int(snaps[label]["row_count"])
        assert snaps[label]["precision"] == fx.ACTIVE_VERSIONS[k][1]
        # distinct legal entities and rows without an establishable entity (BR-02)
        assert len({r["entity_key"] for r in rows if r["entity_key"]}) == len({t["entity"] for t in truth if t["entity"]})
        assert sum(1 for r in rows if not r["entity_key"]) == sum(1 for t in truth if not t["entity"])
        # geography per municipality, unknown kept apart
        for code, _name, _d in fx.MUNICIPALITIES:
            assert sum(1 for r in rows if r["municipality_code"] == code) == sum(1 for t in truth if t["municipality"] == code)
        assert sum(1 for r in rows if not r["municipality_code"]) == sum(1 for t in truth if t["municipality"] is None)
        for sport in {t["sport"] for t in truth}:
            assert sum(1 for r in rows if r["sport_id"] == sport) == sum(1 for t in truth if t["sport"] == sport)


def test_surrogate_keys_and_no_identifier_leak(built):
    world = fx.World()
    text = "\n".join(p.read_text(encoding="utf-8") for p in built["bundle"].rglob("*") if p.is_file())
    for club in world.clubs:
        assert club.regno not in text
        assert club.eik not in text
        assert f"СК Синтетичен {club.regno}" not in text
    assert "Синтетичен Представител" not in text and "example.invalid" not in text and "ул. Синтетична" not in text
    fact = read_csv(built["bundle"] / "registration_fact.csv")
    keys = sorted({int(r["reg_key"]) for r in fact if r["reg_key"]})
    assert keys == list(range(1, len(keys) + 1))  # dense, deterministic integers
    events = read_csv(built["bundle"] / "registration_event.csv")
    assert len(events) == len(keys)


def test_entity_rules_never_invent_a_legal_entity(built):
    fact = read_csv(built["bundle"] / "registration_fact.csv")
    latest = [r for r in fact if r["snapshot_id"] == "A_2025-06-20"]
    rules = {}
    for r in latest:
        rules[r["entity_rule"]] = rules.get(r["entity_rule"], 0) + 1
    assert rules["unknown"] == 2  # invalid check digit and a ten-digit value
    assert all((r["entity_key"] == "") == (r["entity_rule"] == "unknown") for r in fact)
    first = [r for r in fact if r["snapshot_id"] == "A_2021-11"]
    assert sum(1 for r in first if r["entity_rule"] == "registration_history") == 1
    # one legal entity with two concurrent registrations: two rows, one entity key (AC-04)
    by_entity = {}
    for r in latest:
        if r["entity_key"]:
            by_entity.setdefault(r["entity_key"], []).append(r)
    doubles = [v for v in by_entity.values() if len(v) == 2]
    assert len(doubles) == 1 and {d["federation_id"] for d in doubles[0]} == {"901", "905"}


def test_row_without_valid_number_is_kept_as_unknown(built):
    fact = read_csv(built["bundle"] / "registration_fact.csv")
    bad = [r for r in fact if r["reg_key"] == ""]
    assert len(bad) == 1 and bad[0]["snapshot_id"] == "A_2021-12"
    assert bad[0]["sport_id"] == "s000" and bad[0]["federation_id"] == "000" and bad[0]["name_rev"] == ""


def test_categories_federations_and_scope_change(built):
    sports = {r["sport_id"]: r for r in read_csv(built["bundle"] / "sport_category.csv")}
    feds = {r["federation_id"]: r for r in read_csv(built["bundle"] / "federation.csv")}
    assert sports["s902"]["canonical_name"] == fx.TENNIS_NEW_LABEL and sports["s902"]["comparability"] == "scope_changed"
    assert sports["s903"]["canonical_name"] == "плуване, водна топка"  # combined category is one category (AC-05)
    assert sports["s904"]["prefixes"] == "904|944"  # one category, two federations over time
    assert feds["904"]["same_name_federation_ids"] == "944" and feds["944"]["same_name_federation_ids"] == "904"
    assert feds["904"]["sport_id"] == feds["944"]["sport_id"] == "s904"
    labels = {(r["snapshot_id"], r["sport_id"]): r["label"] for r in read_csv(built["bundle"] / "sport_snapshot_label.csv")}
    assert labels[("A_2025-03-10", "s902")] == "тенис"  # the wider scope is not written back in time
    assert labels[("A_2025-06-20", "s902")] == fx.TENNIS_NEW_LABEL


def test_name_revision_marks_a_rename_without_the_name(built):
    fact = read_csv(built["bundle"] / "registration_fact.csv")
    by_key = {}
    for r in fact:
        if r["reg_key"]:
            by_key.setdefault(r["reg_key"], {})[r["snapshot_id"]] = r["name_rev"]
    renamed = [v for v in by_key.values() if set(v.values()) == {"1", "2"}]
    assert len(renamed) == 1
    assert renamed[0]["A_2025-01"] == "1" and renamed[0]["A_2025-03-10"] == "2"


def test_deletion_events(built):
    events = read_csv(built["bundle"] / "deletion_event.csv")
    obs = read_csv(built["bundle"] / "deletion_observation.csv")
    assert len(events) == 15 and len(obs) == 13 + 15  # cumulative lists are not summed
    assert sum(1 for e in events if e["date_quality"] == "ok") == 6
    assert sum(1 for e in events if e["date_quality"] == "sequential_autofill_suspect") == 8
    assert sum(1 for e in events if e["date_quality"] == "equals_registration_date") == 1
    assert all(e["reg_key"] == "" for e in events if e["match_status"] in ("ambiguous", "unmatched"))
    assert {e["reason_category"] for e in events} >= {"membership_terminated_by_federation", "unknown", "court_ruling"}
    assert "deletion_reason" not in events[0]


def test_geometry_assets(built):
    manifest = json.loads((built["bundle"] / "manifest.json").read_text(encoding="utf-8"))
    for fname, n in (("geo/districts.geojson", 3), ("geo/municipalities.geojson", 7)):
        gj = json.loads((built["bundle"] / fname).read_text(encoding="utf-8"))
        assert len(gj["features"]) == n
        assert all(set(f["properties"]) == {"code", "name"} for f in gj["features"])
        assert all(f["geometry"]["type"] in ("Polygon", "MultiPolygon") for f in gj["features"])
    assert {g["level"] for g in manifest["geo_sources"]} == {"district", "municipality"}
    assert all(g["target_crs"] == "EPSG:4326" and g["tolerance_m"] > 0 and g["attribution"] for g in manifest["geo_sources"])
    assert manifest["data_mode"] == "fixture"


def test_two_builds_are_byte_identical(built, tmp_path):
    from sportatlas_app.etl.inventory import select_inputs
    from sportatlas_app.etl.reference import ensure_reference
    from sportatlas_app.etl.sync_runner import reviewed_for
    from sportatlas_app.etl.workflow import build_default

    settings = built["settings"]
    refs = ensure_reference(settings, offline=True)
    selection = select_inputs(settings, reviewed_for(settings))
    a = build_default(settings, refs, selection, tmp_path / "a")
    b = build_default(settings, refs, selection, tmp_path / "b")
    assert a.revision_id == b.revision_id == built["bundle"].name
    assert a.manifest["files"] == b.manifest["files"]
    assert a.manifest["content_hash"] == b.manifest["content_hash"]
    for f in a.manifest["files"]:
        assert (a.path / f["name"]).read_bytes() == (b.path / f["name"]).read_bytes()


def test_catalog_names_stay_in_the_private_zone(built):
    import pandas as pd

    names = pd.read_parquet(built["settings"].processed / "catalog_names.parquet")
    assert set(names.columns) == {"revision_id", "reg_key", "name_rev", "display_name", "withheld"}
    assert names["display_name"].str.startswith("СК Синтетичен").all()
    assert not any(built["bundle"].rglob("*.parquet"))


# ----------------------------- verification: positive and negative cases -----------------------------
def test_verify_passes_on_a_clean_bundle(built):
    checks = verify(built["bundle"], built)
    assert not failed(checks)
    assert {c.check_id for c in checks} >= {"privacy_scan", "foreign_keys", "balance_consecutive_versions", "geometry_assets"}


def test_verify_detects_changed_file(copy, built):
    with open(copy / "district.csv", "a", encoding="utf-8") as fh:
        fh.write("ZZZ,Подправена\n")
    assert "files_match_manifest" in failed(verify(copy, built))


def test_verify_detects_duplicate_registration_key(copy, built):
    def dup(header, rows):
        i, s = header.index("reg_key"), header.index("snapshot_id")
        same = [r for r in rows if r[s] == "A_2025-06-20" and r[i]]
        same[1][i] = same[0][i]
        return header, rows

    tamper(copy, "registration_fact.csv", dup)
    assert "registration_key_unique_per_snapshot" in failed(verify(copy, built))


def test_verify_detects_dangling_reference_and_bad_enum(copy, built):
    def break_fk(header, rows):
        rows[0][header.index("municipality_code")] = "NOPE1"
        rows[1][header.index("benefit")] = "charity"
        return header, rows

    tamper(copy, "registration_fact.csv", break_fk)
    assert {"foreign_keys", "enumerations"} <= failed(verify(copy, built))


def test_verify_detects_forbidden_and_demographic_columns(copy, built):
    from sportatlas_app.etl.bundle_verify import forbidden_columns

    assert forbidden_columns(["club_name", "eik", "registration_no", "contact_email", "seat"]) == [
        "club_name",
        "eik",
        "registration_no",
        "contact_email",
        "seat",
    ]
    assert forbidden_columns(["placeholder_regno", "registration_date", "name_rev", "settlement_code"]) == []

    def add_col(header, rows):
        return header + ["population"], [r + ["1000"] for r in rows]

    tamper(copy, "district.csv", add_col)
    bad = failed(verify(copy, built))
    assert "columns:district.csv" in bad  # the fixed column list blocks any extra column first


def test_verify_detects_planted_sensitive_values(copy, built):
    world = fx.World()

    def plant_name(header, rows):
        rows[0][header.index("note")] = f"СК Синтетичен {world.clubs[0].regno}"
        return header, rows

    tamper(copy, "sport_category.csv", plant_name)
    checks = verify(copy, built)
    assert "privacy_scan" in failed(checks)
    detail = next(c.detail for c in checks if c.check_id == "privacy_scan")
    assert world.clubs[0].regno not in detail  # findings never echo the value


def test_verify_detects_contact_patterns_and_identifiers(copy, built):
    world = fx.World()

    def plant(header, rows):
        rows[0][header.index("note")] = "club1" + "@" + "example.invalid"
        rows[1][header.index("note")] = world.clubs[3].eik
        return header, rows

    tamper(copy, "federation.csv", plant)
    assert "privacy_scan" in failed(verify(copy, built))


def test_verify_detects_unofficial_reference_name(copy, built):
    def rename(header, rows):
        rows[0][header.index("name")] = "Измислено място"
        return header, rows

    tamper(copy, "settlement.csv", rename)
    assert "reference_names_from_official_classifier" in failed(verify(copy, built))


def test_verify_detects_geometry_code_mismatch(copy, built):
    path = copy / "geo" / "municipalities.geojson"
    gj = json.loads(path.read_text(encoding="utf-8"))
    gj["features"] = gj["features"][:-1]
    path.write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    import hashlib

    manifest = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
    for f in manifest["files"]:
        if f["name"] == "geo/municipalities.geojson":
            f["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (copy / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    assert "geometry_assets" in failed(verify(copy, built))


def test_verify_detects_unknown_geography_and_category_excess(copy, built):
    def blank(header, rows):
        m, s, sp, fed = (header.index(c) for c in ("municipality_code", "snapshot_id", "sport_id", "federation_id"))
        n = 0
        for r in rows:
            if r[s] == "A_2025-06-20" and n < 10:
                r[m], r[header.index("settlement_code")], r[sp], r[fed] = "", "", "s000", "000"
                n += 1
        return header, rows

    def add_unknown(header, rows):
        if not any(r[0] == "s000" for r in rows):
            rows.append(["s000", "неизвестна категория", "", "", "", "stable", ""])
        return header, rows

    def add_unknown_fed(header, rows):
        if not any(r[0] == "000" for r in rows):
            rows.append(["000", "неизвестна федерация", "s000", "", "", "", "stable", ""])
        return header, rows

    tamper(copy, "sport_category.csv", add_unknown)
    tamper(copy, "federation.csv", add_unknown_fed)
    tamper(copy, "registration_fact.csv", blank)
    bad = failed(verify(copy, built))
    assert {"unknown_municipality_share", "unknown_category_rows"} <= bad


def test_verify_detects_unobserved_deletion_and_older_latest_version(copy, built):
    def drop(header, rows):
        return header, rows[:-1]

    tamper(copy, "deletion_observation.csv", lambda h, r: (h, [x for x in r if x[1] != "1"]))
    checks = verify(copy, built, current_latest_label="2099-01-01")
    assert {"every_deletion_event_observed", "latest_version_not_older_than_current"} <= failed(checks)
