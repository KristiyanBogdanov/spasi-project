"""Privacy checks on synthetic data with planted "sensitive" values - the checks must catch them (NF-05)."""

from __future__ import annotations

import json
import re

import pytest

from sportatlas_app.etl import privacy_check as pc
from sportatlas_app.etl.bundle_verify import build_sensitive_index

REGNO = re.compile(r"(?<!\d)9\d\d-\d{3}(?!\d)")
FORBIDDEN_KEYS = pc.FORBIDDEN_KEYS


def planted_values(world) -> list[str]:
    values = []
    for i, club in enumerate(world.clubs, start=1):
        values += [club.eik, f"Синтетичен Представител {i:03d}", f"ул. Синтетична {i}", "0888" + f"{100000 + i:06d}"]
        values.append(f"СК Синтетичен {club.regno}")
    return values


def crawl(env) -> list[tuple[str, str]]:
    """Every public route with representative parameters, as the stage check does on real data."""
    dims = env.ok("/dimensions")["data"]
    snaps = [s["label"] for s in env.ok("/snapshots")["data"]["active"]]
    a, b = snaps[0], snaps[-1]
    d0, d1 = dims["districts"][0]["code"], dims["districts"][1]["code"]
    m0 = dims["municipalities"][0]["code"]
    sports = [s["id"] for s in dims["sports"]]
    feds = [f["id"] for f in dims["federations"]]
    targets = [
        ("/capabilities", {}),
        ("/status", {}),
        ("/metadata", {}),
        ("/snapshots", {}),
        ("/dimensions", {}),
        ("/overview", {}),
    ]
    for snap in snaps:
        targets += [
            ("/overview", {"snapshot": snap}),
            ("/regions", {"level": "municipality", "snapshot": snap}),
            ("/sports", {"snapshot": snap}),
            ("/federations", {"snapshot": snap}),
        ]
    targets += [
        ("/regions", {"level": "district", "snapshot": a, "b": b, "metric": "entities"}),
        ("/regions/district/" + d0, {}),
        ("/regions/municipality/" + m0, {}),
        ("/history", {"metric": "entities", "dim": "region", "level": "district", "series": f"{d0},{d1}"}),
        ("/history", {"metric": "diversity", "granularity": "year"}),
        ("/transitions", {"a": a, "b": b}),
        ("/transitions/consecutive", {}),
        ("/events", {"type": "registrations", "granularity": "month"}),
        ("/events", {"type": "deletions", "granularity": "month"}),
        ("/compare", {"kind": "district", "ids": f"{d0},{d1}", "a": a, "b": b, "context": "true"}),
        ("/geometry/district", {}),
        ("/geometry/municipality", {}),
        ("/clubs", {"q": "Синтетичен"}),
        ("/clubs", {}),
    ]
    targets += [(f"/sports/{s}", {"level": "municipality"}) for s in sports]
    targets += [(f"/federations/{f}", {}) for f in feds]
    exports = {
        "region_profile": {"level": "district", "code": d0},
        "transitions": {"a": a, "b": b},
        "compare": {"kind": "district", "ids": f"{d0},{d1}"},
        "sport_profile": {"id": sports[0]},
        "federation_profile": {"id": feds[0]},
        "events": {"type": "deletions"},
        "regions": {"level": "municipality"},
    }
    from sportatlas_app.api.csv_export import REPORTS

    targets += [(f"/export/{r}.csv", exports.get(r, {})) for r in REPORTS]
    out = []
    for path, params in targets:
        r = env.get(path, **params)
        assert r.status_code in (200, 403), (path, r.status_code)
        out.append((path, r.text))
    return out


def keys_of(obj, found: set[str]) -> set[str]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            keys_of(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_of(v, found)
    return found


def test_api_crawl_with_catalog_off_exposes_no_identifying_value(api):
    """§16.4 step 4 on synthetic data: no name, number, identifier, contact or forbidden key anywhere."""
    planted = planted_values(api.world)
    index = build_sensitive_index(api.settings.egov_raw)
    assert index and sum(len(v) for v in index.values()) > 100  # the index really holds the planted raw values
    from sportatlas.privacy import scan_text

    responses = crawl(api)
    assert len(responses) > 60
    for path, body in responses:
        for value in planted:
            assert value not in body, f"{path}: planted value leaked"
        assert not REGNO.search(body), f"{path}: a registration number pattern leaked"
        assert not pc._pattern_hits(body), f"{path}: contact pattern"
        assert not [h for h in scan_text(body, index) if h["kind"].startswith("registry_")], f"{path}: indexed sensitive value"
        if body.startswith("{") and "/geometry/" not in path:
            keys = keys_of(json.loads(body), set())
            assert not keys & FORBIDDEN_KEYS, f"{path}: forbidden keys {keys & FORBIDDEN_KEYS}"
            assert not [k for k in keys if any(w in k.lower() for w in pc.DEMOGRAPHIC_WORDS)]


def test_crawl_helper_detects_a_leak_when_one_is_planted(api_catalog):
    """The same scan must fail on the catalogue-enabled stack, where synthetic names are served on purpose."""
    planted = planted_values(api_catalog.world)
    leaked = [path for path, body in crawl(api_catalog) if any(v in body for v in planted)]
    assert leaked and all(p.startswith("/clubs") for p in leaked)  # names appear only in the catalogue route


def test_pattern_scanner_finds_contacts_but_not_hashes():
    mail = "club7" + "@" + "example.invalid"
    phone = "0888" + "123456"
    assert [k for k, _ in pc._pattern_hits(f"contact: {mail} tel {phone}")] == ["email_pattern", "phone_pattern"]
    digest = "ab" + phone + "cdef0123"  # the same digits inside a hash are not a phone number
    assert pc._pattern_hits(f'"sha256": "{digest}"') == []
    assert pc._pattern_hits("integrity sha512-" + phone + "AbC=") == []


def test_git_scan_reports_file_and_line_never_the_value(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    secret_name = "Спортен клуб Таен Пример Едно"
    (repo / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "src" / "leak.md").write_text("ред едно\nтук е " + secret_name.lower() + "\n", encoding="utf-8")
    (repo / "src" / "mail.txt").write_text("a\nb\nwrite to someone" + "@" + "example.invalid\n", encoding="utf-8")
    (repo / "data" / "raw" / "private").mkdir(parents=True)
    (repo / "data" / "raw" / "private" / "dump.csv").write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(pc, "REPO", repo)
    monkeypatch.setattr(pc, "git_visible_files", lambda: [p for p in repo.rglob("*") if p.is_file()])
    index = {"representation": set(), "address": set(), "contact": set(), "club_name": {secret_name.lower()}, "eik": set()}
    assert pc.step_git_files(index) is False
    out = capsys.readouterr().out
    assert "src/leak.md:2 registry_club_name_value" in out and "src/mail.txt:3 email_pattern" in out
    assert "PRIVATE PATH VISIBLE TO GIT data/raw/private/dump.csv" in out
    assert secret_name.lower() not in out.lower() and "example.invalid" not in out
    (repo / "src" / "leak.md").unlink()
    (repo / "src" / "mail.txt").unlink()
    (repo / "data" / "raw" / "private" / "dump.csv").unlink()
    assert pc.step_git_files(index) is True


def test_openapi_schema_and_database_have_no_demographic_or_identifying_fields(api):
    from sqlalchemy import text

    spec = api.client.get("/api/openapi.json").json()
    names = keys_of(spec, set())
    assert not [n for n in names if any(w in n.lower() for w in pc.DEMOGRAPHIC_WORDS)]
    with api.engine.connect() as conn:
        cols = conn.execute(
            text(
                "SELECT table_schema, table_name, column_name FROM information_schema.columns "
                "WHERE table_schema IN ('core', 'ops', 'catalog')"
            )
        ).all()
    assert len(cols) > 100
    bad = [
        c
        for c in cols
        if any(w in c.column_name.lower() for w in pc.DEMOGRAPHIC_WORDS)
        or c.column_name in ("eik", "registration_no", "club_name", "address", "phone", "email", "representation")
    ]
    assert bad == []
    # the only place a name may live is catalog.club_name.display_name
    name_cols = [(c.table_schema, c.table_name) for c in cols if c.column_name == "display_name"]
    assert name_cols == [("catalog", "club_name")]


@pytest.mark.parametrize(
    "text_in,expected", [("население на общината", True), ("per_capita", True), ("спортни категории", False)]
)
def test_demographic_word_list(text_in, expected):
    assert any(w in text_in.lower() for w in pc.DEMOGRAPHIC_WORDS) is expected
