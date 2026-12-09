"""API contract tests on the synthetic fixture database (spec §9, §15.1)."""
import csv
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient

from sportatlas_app.api.app import create_app
from sportatlas_app.config import Settings


@pytest.fixture(scope="module")
def client(built_dir):
    return TestClient(create_app(Settings(data_dir=built_dir, sync_enabled=False), start_background=False))


@pytest.fixture(scope="module")
def dbq(built_dir):
    conn = sqlite3.connect(built_dir / "sportatlas.sqlite")
    yield lambda sql, *a: conn.execute(sql, a).fetchall()
    conn.close()


def test_meta_shape(client):
    m = client.get("/api/meta").json()
    labels = [v["label"] for v in m["versions"]]
    assert labels == sorted(labels, key=lambda l: l + "-99")  # oldest -> newest
    assert m["versions"][0]["display"] == "07.2019" and m["versions"][-1]["display"] == "25.09.2026"
    assert m["default_b_for"]["2019-07"] == "2019-07"  # first version compares with itself
    assert len(m["districts"]) == 28 and len(m["municipalities"]) == 265
    assert {"slug", "name", "short"} <= set(m["sports"][0])
    assert m["sources"]["boundaries_version"] == "2024.1"
    assert m["sources"]["terms_of_use_name"].endswith("(CC0).")


def test_version_errors(client):
    assert client.get("/api/overview?v=1999-01").status_code == 404
    assert client.get("/api/overview?v=1999-01").json() == {"error": "unknown_version"}
    r = client.get("/api/overview?v=2025-08-21&b=2026-09-25")
    assert r.status_code == 400
    assert client.get("/api/overview?v=2019-07&b=2019-07").status_code == 200
    assert client.get("/api/map?level=x").status_code == 400
    assert client.get("/api/sports?kind=x").status_code == 400
    assert client.get("/api/deletions?by=x").status_code == 400
    assert client.get("/api/places/XXX99").status_code == 404
    assert client.get("/api/sports/nope").status_code == 404
    assert client.get("/api/places/QAA01/clubs?limit=501").status_code == 400


def test_overview_and_default_base(client, dbq):
    o = client.get("/api/overview").json()
    assert o["v"] == "2026-09-25" and o["b"] == "2025-08-21"
    (clubs, legal) = dbq("SELECT t.clubs, t.legal_entities FROM version_totals t ORDER BY version_id DESC LIMIT 1")[0]
    assert o["clubs"] == clubs and o["legal_entities"] == legal
    assert set(o) >= {"sports", "sports_b", "federations", "federations_b", "municipalities_with_club", "municipalities_with_club_b"}
    o2 = client.get("/api/overview?v=2025-01").json()
    assert o2["b"] == "2022-04"  # latest version at least 12 months earlier


def test_map_levels_and_sport(client, dbq):
    m = client.get("/api/map").json()
    assert len(m["units"]) == 265 and {"code", "name", "district", "clubs", "clubs_b", "sports"} <= set(m["units"][0])
    d = client.get("/api/map?level=d").json()
    assert len(d["units"]) == 28
    total_v = sum(u["clubs"] for u in d["units"])
    assert total_v == client.get("/api/overview").json()["clubs"]
    s = client.get("/api/map?sport=futbol").json()
    u = next(x for x in s["units"] if x["clubs"] > 0)
    assert "clubs_all" in u and "sports" not in u and u["clubs_all"] >= u["clubs"]


def test_place_profile(client):
    p = client.get("/api/places/QAA01").json()
    assert p["kind"] == "municipality" and p["district"]["code"] == "QAA" and p["rank"] == 1 and p["rank_of"] == 265
    assert p["district_totals"]["clubs"] >= p["clubs"]
    assert sum(x["clubs"] for x in p["by_sport"]) == p["clubs"]
    assert sum(x["clubs_b"] for x in p["by_sport"]) == p["clubs_b"]
    assert len(p["series"]) == 11 and p["series"][-1]["clubs"] == p["clubs"]
    d = client.get("/api/places/QAA").json()
    assert d["kind"] == "district" and d["municipalities_count"] == 10 and d["rank_of"] == 28


def test_place_clubs_paging_search_and_sort(client):
    r = client.get("/api/places/QAA01/clubs?limit=5").json()
    assert len(r["items"]) == 5 and r["total"] > 5
    names = [i["name"] for i in client.get("/api/places/QAA01/clubs?limit=500").json()["items"]]
    assert names == sorted(names, key=str.casefold)
    it = r["items"][0]
    assert set(it) >= {"name", "sport", "federation", "settlement", "registration_month"}
    assert it["settlement"].startswith("гр. ")
    assert len(it["registration_month"]) == 7 and it["registration_month"][2] == "."
    hit = client.get("/api/places/QAA01/clubs", params={"q": "синтетичен 1"}).json()
    assert hit["total"] >= 1 and all("синтетичен 1" in i["name"].casefold() for i in hit["items"])
    assert client.get("/api/places/QAA01/clubs", params={"q": "няма такъв"}).json()["total"] == 0
    assert client.get("/api/places/QAA01/clubs", params={"q": "%"}).json()["total"] == 0
    fb = client.get("/api/places/QAA01/clubs?sport=futbol").json()
    assert all(i["sport"] == "футбол" for i in fb["items"])
    for i in fb["items"]:
        assert "registration_no" not in i and "eik" not in i


def test_sports_lists_and_heatmap(client):
    s = client.get("/api/sports").json()["items"]
    assert s == sorted(s, key=lambda x: -x["clubs"])
    assert all({"slug", "name", "short", "clubs", "clubs_b", "municipalities_with_club", "municipalities_with_club_b"} <= set(x) for x in s)
    f = client.get("/api/sports?kind=federations").json()["items"]
    assert f and f[0]["municipalities_with_club"] is None
    h = client.get("/api/sports/heatmap").json()
    assert len(h["rows"]) == 28 and len(h["sports"]) <= 12
    assert all(len(r["values"]) == len(h["sports"]) for r in h["rows"])
    assert h["rows"][0]["clubs"] >= h["rows"][-1]["clubs"]


def test_sport_profile_and_clubs(client):
    p = client.get("/api/sports/futbol").json()
    assert p["name"] == "футбол" and p["federations"][0]["name"]
    assert p["clubs"] == sum(x["clubs"] for x in p["by_municipality"])  # every synthetic row has a municipality
    assert p["clubs"] == sum(x["clubs"] for x in p["by_district"])
    assert 0 < p["share"] < 1
    assert p["districts_with_club"] == sum(1 for x in p["by_district"] if x["clubs"] > 0)
    c = client.get("/api/sports/futbol/clubs?district=QAA").json()
    assert c["total"] > 0 and set(c["items"][0]) >= {"name", "municipality", "registration_month"}


def test_trends_window_and_deletions(client, dbq):
    t = client.get("/api/trends").json()
    assert len(t["series"]) == 11 and t["series"][0]["removed"] == 0
    labels = [s["label"] for s in t["series"]]
    i, j = labels.index("2025-08-21"), labels.index("2026-09-25")
    assert t["window"]["added"] == sum(s["added"] for s in t["series"][i + 1:j + 1])
    d = client.get("/api/deletions").json()
    assert d["keys"] and all(len(y["values"]) == len(d["keys"]) for y in d["years"])
    assert d["years"][-1]["partial_until"] == "2026-09-25"
    assert sum(y["total"] for y in d["years"]) == dbq("SELECT COUNT(*) FROM deletion_records WHERE deletion_date IS NOT NULL")[0][0]
    early = client.get("/api/deletions?v=2025-01&by=reason").json()
    assert all(y["year"] <= 2025 for y in early["years"])
    assert all(k["label"] for k in early["keys"])
    # keys (and therefore colours) do not depend on v
    assert [k["key"] for k in client.get("/api/deletions?v=2025-08-21").json()["keys"]] == [k["key"] for k in d["keys"]]


def test_clubs_csv(client):
    r = client.get("/api/clubs.csv?place=QAA01&v=2026-09-25")
    assert r.status_code == 200
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in r.content
    assert 'filename="sportatlas_klubove_alfa_2026-09-25.csv"' in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == ["клуб", "спорт", "федерация", "населено място", "вписан"]
    total = client.get("/api/places/QAA01/clubs").json()["total"]
    assert len(rows) - 1 == total  # the whole list, not one page
    assert all(len(x[4]) == 7 and x[4][4] == "-" for x in rows[1:])
    s = client.get("/api/clubs.csv?sport=futbol&district=QAA")
    assert 'sportatlas_klubove_futbol_alfa_' in s.headers["content-disposition"]
    assert list(csv.reader(io.StringIO(s.content.decode("utf-8-sig"))))[0] == ["клуб", "община", "вписан"]
    assert client.get("/api/clubs.csv").status_code == 400


def test_geo_and_caching(client):
    g = client.get("/api/geo/municipalities")
    assert g.status_code == 200 and "max-age=86400" in g.headers["cache-control"]
    assert len(g.json()["features"]) == 265
    assert client.get("/api/geo/other").status_code == 404
    r = client.get("/api/overview")
    assert r.headers["cache-control"] == "public, max-age=300" and r.headers["etag"]
    assert client.get("/api/overview", headers={"If-None-Match": r.headers["etag"]}).status_code == 304


def test_spa_fallback_never_masks_api(client):
    assert client.get("/api/unknown").status_code == 404
