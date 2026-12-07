"""API contract: envelope, validation, errors, revisions, caching headers, CSV, limits, catalogue, scope."""

from __future__ import annotations

import csv
import io
import json

import pytest
from sqlalchemy import text

from sportatlas_app.api.csv_export import REPORTS, safe_cell
from sportatlas_app.api.ratelimit import RateLimiter, TrustedProxies

ENVELOPE = {"dataset_revision", "snapshot", "a", "b", "filters", "metric", "unit", "methodology_version", "warnings", "source"}
ROUTES = [
    ("/overview", {}),
    ("/snapshots", {}),
    ("/dimensions", {}),
    ("/regions", {"level": "municipality"}),
    ("/regions", {"level": "district", "b": "2025-06-20", "snapshot": "2021-11"}),
    ("/regions/district/TSA", {}),
    ("/regions/municipality/TSB01", {"sport": "s901"}),
    ("/history", {"metric": "entities", "dim": "region", "level": "district", "series": "TSA,TSB"}),
    ("/transitions", {"a": "2021-11", "b": "2025-06-20"}),
    ("/transitions/consecutive", {"from": "2021-12"}),
    ("/events", {"type": "registrations", "granularity": "month"}),
    ("/events", {"type": "deletions"}),
    ("/compare", {"kind": "sport", "ids": "s901,s902", "context": "true"}),
    ("/sports", {"q": "тенис"}),
    ("/sports/s901", {"level": "municipality"}),
    ("/federations", {"sort": "name"}),
    ("/federations/901", {}),
]


@pytest.mark.parametrize("path,params", ROUTES)
def test_every_report_carries_the_common_envelope(api, path, params):
    d = api.ok(path, **params)
    assert ENVELOPE <= set(d), sorted(ENVELOPE - set(d))
    assert d["dataset_revision"].startswith("r-") and d["methodology_version"]
    assert d["source"]["publisher"] and "data" in d
    assert "fixture_data" in [w["code"] for w in d["warnings"]]  # fixture data is never presented as live data
    assert "NaN" not in json.dumps(d) and "Infinity" not in json.dumps(d)


def test_health_capabilities_status_metadata(api):
    assert api.ok("/healthz") == {"status": "ok"}
    assert api.ok("/readyz")["status"] == "ready"
    caps = api.ok("/capabilities")
    assert caps["catalog"] is False and caps["scheduler"] == "disabled" and caps["data_mode"] == "fixture"
    assert caps["bootstrap"]["state"] == "completed" and caps["current_revision"].startswith("r-")
    st = api.ok("/status")
    assert st["status"] == "ok" and st["scheduler"] == "disabled" and st["last_successful_publish_at"]
    assert st["resource_counts"] == {"accepted": 8, "reviewed_exclusion": 1}
    assert st["runs"][0]["kind"] == "bootstrap" and [s["step"] for s in st["runs"][0]["steps"]][-1] == "finalize"
    meta = api.ok("/metadata")
    assert meta["unofficial"] is True and meta["rules"]["identity"] and meta["methodology"]["gap_break_days"] == 62
    assert {g["level"] for g in meta["reference"]["geo_sources"]} == {"district", "municipality"}
    assert meta["operator_contact"] is None


def test_list_parameters_are_normalised(api):
    d = api.ok("/regions", level="district", sport="s902, s901,s902")
    assert d["filters"]["sports"] == ["s901", "s902"]
    same = api.ok("/regions", level="district", sport="s901,s902")
    assert same["data"] == d["data"]


@pytest.mark.parametrize(
    "path,params,code,param",
    [
        ("/regions", {"level": "village"}, "invalid_parameter", "level"),
        ("/regions", {"metric": "reach_districts"}, "invalid_parameter", "metric"),
        ("/regions", {"sport": "s999"}, "invalid_parameter", "sport"),
        ("/regions", {"federation": "abc"}, "invalid_parameter", "federation"),
        ("/regions", {"level": "district", "district": "TSA"}, "invalid_parameter", "district"),
        ("/regions", {"snapshot": "2025-06-20", "b": "2021-11"}, "invalid_parameter", "b"),
        ("/history", {"metric": "registrations", "dim": "region", "series": "TSA"}, "invalid_parameter", "level"),
        ("/history", {"dim": "sport", "series": "s901", "sport": "s902"}, "invalid_parameter", "sport"),
        ("/history", {"series": "TSA"}, "invalid_parameter", "series"),
        ("/history", {"from": "2025-06-20", "to": "2021-11"}, "invalid_parameter", "from"),
        ("/history", {"granularity": "week"}, "invalid_parameter", "granularity"),
        ("/transitions", {"a": "2025-06-20", "b": "2021-11"}, "invalid_parameter", "a"),
        ("/transitions", {"a": "2021-11"}, "invalid_parameter", "b"),
        ("/events", {"type": "closures"}, "invalid_parameter", "type"),
        ("/events", {"from": "last year"}, "invalid_parameter", "from"),
        ("/compare", {"kind": "district", "ids": "TSA"}, "invalid_parameter", "ids"),
        ("/compare", {"kind": "club", "ids": "a,b"}, "invalid_parameter", "kind"),
        (
            "/compare",
            {"kind": "district", "ids": "TSA,TSB", "snapshot": "2021-11", "a": "2021-11", "b": "2021-12"},
            "invalid_parameter",
            "snapshot",
        ),
        (
            "/regions",
            {"level": "district", "region": "TSA", "sport": "s901", "revision": "latest"},
            "invalid_parameter",
            "revision",
        ),
    ],
)
def test_invalid_parameters_are_rejected_before_any_query(api, path, params, code, param):
    r = api.get(path, **params)
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == code and body["details"]["parameter"] == param
    assert set(body) <= {"code", "message", "details"} and "Traceback" not in r.text


def test_limits_on_targets_and_filters(api):
    six = api.get("/compare", kind="municipality", ids="TSA01,TSA02,TSA03,TSB01,TSB02,TSC01")
    assert six.status_code == 422 and six.json()["code"] == "too_many_targets" and six.json()["details"]["limit"] == 5
    many = api.get("/regions", sport=",".join(f"s{n:03d}" for n in range(100, 160)))
    assert many.status_code == 422 and many.json()["code"] == "too_many_targets"
    assert api.get("/history", dim="sport", series="s901,s902,s903,s904,s905,s000").json()["code"] == "too_many_targets"


def test_unknown_snapshot_route_and_population_requests(api):
    r = api.get("/overview", snapshot="2023-06")
    assert r.status_code == 404 and r.json()["code"] == "unknown_snapshot" and r.json()["details"]["nearest"]
    assert api.get("/no-such-route").status_code == 404 and api.get("/no-such-route").json()["code"] == "not_found"
    assert api.get("/regions/district/NOPE").json()["code"] == "not_found"
    assert api.get("/sports/s999").json()["code"] == "not_found"
    # AC-12: nothing demographic exists - neither a metric, nor a route, nor a field
    for metric in ("population", "per_capita", "registrations_per_10k"):
        bad = api.get("/regions", metric=metric)
        assert bad.status_code == 422 and bad.json()["code"] == "invalid_parameter"
        assert api.get("/history", metric=metric).status_code == 422
    for route in ("/population", "/demographics", "/regions/population"):
        assert api.get(route).status_code in (404, 422)
    spec = json.dumps(api.client.get("/api/openapi.json").json()).lower()
    for word in ("population", "per_capita", "inhabitants", "census", "per 10"):
        assert word not in spec


def test_only_get_is_served(api):
    for method in ("post", "put", "patch", "delete"):
        r = getattr(api.client, method)("/api/v1/overview")
        assert r.status_code == 405 and "code" in r.json()


@pytest.mark.parametrize(
    "value", ["'; DROP TABLE core.revision; --", "s901' OR '1'='1", "TSA%27%20OR%201=1", "1;SELECT pg_sleep(5)"]
)
def test_sql_injection_attempts_are_plain_invalid_parameters(api, value):
    for path, params in (
        ("/regions", {"sport": value}),
        ("/regions", {"level": value}),
        ("/regions/district/" + value.replace("/", ""), {}),
        ("/compare", {"kind": "district", "ids": f"TSA,{value}"}),
        ("/sports", {"q": value}),
        ("/overview", {"snapshot": value}),
        ("/overview", {"revision": value}),
        ("/events", {"from": value}),
    ):
        r = api.get(path, **params)
        assert r.status_code in (200, 404, 422), (path, r.status_code)
        assert "syntax error" not in r.text.lower() and "psycopg" not in r.text.lower() and "Traceback" not in r.text
    with api.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.revision")).scalar() >= 1


def test_etag_and_cache_headers(api):
    plain = api.get("/overview")
    assert (
        plain.headers["cache-control"] == "no-cache"
        and plain.headers["etag"]
        and plain.headers["x-content-type-options"] == "nosniff"
    )
    rev = plain.json()["dataset_revision"]
    pinned = api.get("/overview", revision=rev)
    assert "immutable" in pinned.headers["cache-control"] and pinned.json() == plain.json()
    again = api.client.get("/api/v1/overview", params={"revision": rev}, headers={"If-None-Match": pinned.headers["etag"]})
    assert again.status_code == 304
    geo = api.get("/geometry/municipality")
    assert geo.headers["content-type"].startswith("application/geo+json") and len(geo.json()["features"]) == 7
    assert all(set(f["properties"]) == {"code", "name"} for f in geo.json()["features"])
    assert api.get("/geometry/settlement").status_code == 422


def test_errors_never_leak_internals(api, monkeypatch):
    from sportatlas_app.api import reports

    def boom(ctx, p):
        raise RuntimeError("secret value СК Синтетичен 901-001 at /private/path")

    monkeypatch.setitem(reports.BUILDERS, "overview", boom)
    api.refresh()
    r = api.client.get("/api/v1/overview", params={"snapshot": "2021-12"})
    assert r.status_code == 500 and r.json() == {"code": "internal_error", "message": "An internal error occurred."}
    assert "secret" not in r.text and "private" not in r.text


# ------------------------------------- CSV -------------------------------------
def parse_csv(response):
    raw = response.content
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


def test_csv_holds_the_same_numbers_as_json(api):
    """AC-11: the export is the whole report with the same numbers, the applied filters and the provenance."""
    params = {"level": "municipality", "snapshot": "2025-06-20", "sport": "s901,s902"}
    js = api.ok("/regions", **params)
    r = api.get("/export/regions.csv", **params)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert f"sportatlas_regions_2025-06-20_{js['dataset_revision']}.csv" in r.headers["content-disposition"]
    rows = parse_csv(r)
    data_rows = [x for x in rows if x["status"] != "unknown"]
    assert [(x["code"], int(x["value"]), x["status"]) for x in data_rows] == [
        (d["code"], d["value"], d["status"]) for d in js["data"]
    ]
    unknown = [x for x in rows if x["status"] == "unknown"]
    assert len(unknown) == 1 and int(unknown[0]["value"]) == js["unknown"]["value"]
    first = rows[0]
    assert first["snapshot_label"] == "2025-06-20" and first["snapshot_precision"] == "day" and first["unit"] == "registrations"
    assert first["dataset_revision"] == js["dataset_revision"] and first["methodology_version"] == js["methodology_version"]
    assert json.loads(first["filters"])["sports"] == ["s901", "s902"] and "НСИ" in first["geo_reference"]
    assert first["value"].isdigit() and "." in first["share_pct"]  # raw numbers, no thousands separators or percent signs


def test_csv_change_mode_and_other_reports_match_json(api):
    js = api.ok("/regions", level="district", snapshot="2021-11", b="2025-06-20")
    rows = parse_csv(api.get("/export/regions.csv", level="district", snapshot="2021-11", b="2025-06-20"))
    assert [(x["code"], int(x["delta"])) for x in rows if x["status"] != "unknown"] == [
        (d["code"], d["delta"]) for d in js["data"]
    ]
    assert rows[0]["snapshot_b_label"] == "2025-06-20"
    tr = api.ok("/transitions", a="2021-11", b="2025-06-20")["data"]
    row = parse_csv(api.get("/export/transitions.csv", a="2021-11", b="2025-06-20"))[0]
    assert (int(row["appeared"]), int(row["disappeared"]), int(row["changed"])) == (
        tr["appeared"],
        tr["disappeared"],
        tr["changed"],
    )
    hist = api.ok("/history", metric="registrations")["data"]["series"][0]["points"]
    hrows = parse_csv(api.get("/export/history.csv", metric="registrations"))
    assert [int(x["value"]) for x in hrows] == [p["value"] for p in hist]
    years = parse_csv(api.get("/export/history.csv", metric="registrations", granularity="year"))
    assert [x["value"] for x in years if x["status"] == "no_observation"] == ["", ""]  # missing stays empty, never 0
    sp = api.ok("/sports")["data"]
    assert [(x["id"], int(x["registrations"])) for x in parse_csv(api.get("/export/sports.csv"))] == [
        (s["id"], s["registrations"]) for s in sp
    ]


@pytest.mark.parametrize("report", sorted(REPORTS))
def test_every_export_report_is_served(api, report):
    params = {
        "region_profile": {"level": "district", "code": "TSA"},
        "transitions": {"a": "2021-11", "b": "2021-12"},
        "compare": {"kind": "district", "ids": "TSA,TSB"},
        "sport_profile": {"id": "s901"},
        "federation_profile": {"id": "901"},
        "events": {"type": "deletions"},
    }.get(report, {})
    r = api.get(f"/export/{report}.csv", **params)
    assert r.status_code == 200, r.text[:200]
    rows = parse_csv(r)
    assert rows and {"dataset_revision", "methodology_version", "source", "geo_reference", "filters"} <= set(rows[0])


def test_csv_export_refuses_unknown_reports_parameters_and_the_catalogue(api):
    assert api.get("/export/clubs.csv").status_code == 404
    assert api.get("/export/nothing.csv").json()["code"] == "not_found"
    bad = api.get("/export/regions.csv", level="district", page="2")
    assert bad.status_code == 422 and bad.json()["details"]["parameter"] == "page"
    assert api.get("/export/regions.csv", level="nowhere").status_code == 422


def test_formula_injection_is_neutralised():
    for risky in ("=1+1", "+SUM(A1)", "-2+3", "@cmd", "\tx", "\rx"):
        assert safe_cell(risky) == "'" + risky
    assert (
        safe_cell("обикновен текст") == "обикновен текст"
        and safe_cell(-5) == -5
        and safe_cell(None) == ""
        and safe_cell(1.5) == 1.5
    )


def test_csv_quotes_text_and_guards_cells(api):
    from sportatlas_app.api.csv_export import render

    payload = {
        "dataset_revision": "r-000000000000",
        "methodology_version": "1.0",
        "snapshot": {"label": "2025-01", "precision": "month"},
        "filters": {},
        "source": {"publisher": "p"},
        "unit": "registrations",
    }
    body = render(["name", "value"], [['=HYPERLINK("http://x","y")', 3], ['текст, със "кавички"', 4]], payload, {}).decode(
        "utf-8-sig"
    )
    rows = list(csv.reader(io.StringIO(body, newline="")))
    assert rows[1][0] == '\'=HYPERLINK("http://x","y")' and rows[1][1] == "3"
    assert rows[2][0] == 'текст, със "кавички"'
    assert body.count("\r\n") == 3


# ------------------------------------- limits -------------------------------------
def test_rate_limiter_and_trusted_proxy():
    limiter = RateLimiter(3, window_s=60)
    assert [limiter.check("a", now=t)[0] for t in (0, 1, 2, 3)] == [True, True, True, False]
    allowed, retry = limiter.check("a", now=4)
    assert not allowed and 50 < retry <= 61
    assert limiter.check("b", now=4)[0] is True and limiter.check("a", now=61)[0] is True
    proxies = TrustedProxies(("localhost",))
    assert proxies.client_of("127.0.0.1", "203.0.113.9") == "203.0.113.9"  # header trusted from the proxy only
    assert proxies.client_of("198.51.100.7", "203.0.113.9") == "198.51.100.7"


def test_rate_limit_answers_429_with_retry_after(env_factory):
    from tests.conftest import ApiEnv
    from tests.etl.helpers import bootstrap

    settings, engine = env_factory.make(RATE_LIMIT_PER_MINUTE="5", RATE_LIMIT_EXPORT_PER_MINUTE="2")
    assert bootstrap(settings, engine)[0] == 0
    env = ApiEnv(settings, engine)
    codes = [env.get("/snapshots").status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    r = env.get("/snapshots")
    assert r.json()["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1
    assert env.get("/healthz").status_code == 200  # health checks are not limited
    env2 = ApiEnv(settings, engine)
    assert [env2.get("/export/snapshots.csv").status_code for _ in range(3)] == [200, 200, 429]
    env.api_engine.dispose()
    env2.api_engine.dispose()


# ------------------------------------- revisions -------------------------------------
def test_revision_handling_current_old_withdrawn_unknown(env_factory):
    """AC-10: an explicit revision returns the same numbers after a newer publication; a withdrawn or
    unknown one is a clear error and never a silent fallback to the latest."""
    from tests.conftest import ApiEnv
    from tests.etl.helpers import bootstrap
    from tests.etl.test_sync import sync

    settings, engine = env_factory.make(REVISION_RETENTION="2")
    assert bootstrap(settings, engine)[0] == 0
    env = ApiEnv(settings, engine)
    first = env.ok("/overview")
    rev1 = first["dataset_revision"]
    share_url = {"revision": rev1, "snapshot": first["snapshot"]["label"]}
    before = env.ok("/regions", level="municipality", **share_url)
    assert sync(settings, engine, {"new_snapshot"})[0] == 0
    env.refresh()
    now = env.ok("/overview")
    rev2 = now["dataset_revision"]
    assert rev2 != rev1 and now["snapshot"]["label"] == "2025-09-15"
    assert env.ok("/regions", level="municipality", **share_url) == before  # the shared link still shows the same numbers
    assert env.ok("/overview", revision=rev1)["snapshot"]["label"] == "2025-06-20"
    caps = env.ok("/capabilities")
    assert caps["current_revision"] == rev2
    unknown = env.get("/overview", revision="r-0123456789ab")
    assert unknown.status_code == 404 and unknown.json()["code"] == "unknown_revision"
    assert unknown.json()["details"]["current_revision"] == rev2
    assert sync(settings, engine, {"new_snapshot", "duplicate_content"})[0] == 0  # third revision: the first is withdrawn
    env.refresh()
    gone = env.get("/overview", revision=rev1)
    assert gone.status_code == 410 and gone.json()["code"] == "revision_withdrawn"
    assert gone.json()["details"]["current_revision"] not in (rev1, None)
    assert env.get("/geometry/district", revision=rev1).status_code == 410
    env.api_engine.dispose()


def test_no_published_data_is_503_and_status_shows_progress(env_factory):
    from tests.conftest import ApiEnv

    settings, engine = env_factory.make()
    env = ApiEnv(settings, engine)
    r = env.get("/overview")
    assert r.status_code == 503 and r.json()["code"] == "no_published_data"
    assert env.get("/readyz").status_code == 503
    caps = env.ok("/capabilities")
    assert caps["current_revision"] is None and caps["catalog"] is False
    assert env.ok("/status")["status"] == "bootstrapping"
    env.api_engine.dispose()


# ------------------------------------- catalogue -------------------------------------
def test_catalog_off_returns_no_record_anywhere(api):
    """AC-12 / FR-K03: with the flag off there is no path to a club name."""
    assert api.ok("/capabilities")["catalog"] is False
    for params in ({}, {"q": "Синтетичен"}, {"page_size": "100"}, {"snapshot": "2025-06-20", "sport": "s901"}):
        r = api.get("/clubs", **params)
        assert r.status_code == 403 and r.json()["code"] == "feature_disabled"
        assert "Синтетичен" not in r.text and "data" not in r.json()
    with api.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar() == 0
    assert api.get("/export/clubs.csv").status_code == 404


def test_catalog_on_exposes_only_the_allowed_fields(api_catalog):
    env = api_catalog
    assert env.ok("/capabilities")["catalog"] is True
    d = env.ok("/clubs", snapshot="2025-06-20")
    truth = env.world.truth(5)
    assert d["total"] == len(truth) and d["page_size"] == 25 and len(d["data"]) == 25 and d["pages"] == 3
    allowed = {
        "name",
        "name_withheld",
        "name_unavailable",
        "sport_id",
        "sport",
        "federation_id",
        "federation",
        "district_code",
        "district",
        "municipality_code",
        "municipality",
        "settlement_code",
        "settlement_kind",
        "settlement",
        "registration_date",
    }
    assert set(d["data"][0]) == allowed
    text_all = json.dumps(d, ensure_ascii=False)
    world = env.world
    for club in world.clubs[:20]:
        assert club.eik not in text_all  # never an EIK
    assert "901-0" not in text_all.replace("СК Синтетичен 901-0", "")  # the number appears only inside synthetic names
    assert "Представител" not in text_all and "example.invalid" not in text_all and "ул. Синтетична" not in text_all
    assert all(k not in text_all for k in ("reg_key", "entity_key", "benefit", "name_rev"))
    found = env.ok("/clubs", snapshot="2025-06-20", q="преименуван")
    assert found["total"] == 1 and found["data"][0]["name"] == "СК Синтетичен Преименуван 901-002"
    assert env.ok("/clubs", snapshot="2025-01", q="преименуван")["total"] == 0  # the name of the selected version is shown
    tennis = env.ok(
        "/clubs", snapshot="2025-06-20", sport="s902", municipality="TSB01", sort="-registration_date", page_size="100"
    )
    assert tennis["total"] == sum(1 for r in truth if r["sport"] == "s902" and r["municipality"] == "TSB01")
    dates = [r["registration_date"] for r in tennis["data"]]
    assert dates == sorted(dates, reverse=True) and all(r["sport"] == "тенис, падел, пикълбол" for r in tennis["data"])
    assert env.get("/clubs", page_size="101").status_code == 422 and env.get("/clubs", q="x").status_code == 422
    assert env.get("/clubs", sort="eik").status_code == 422 and env.get("/clubs", q="a" * 81).status_code == 422
    wild = env.ok("/clubs", q="%_%")
    assert wild["total"] == 0  # LIKE wildcards in the search text are literals


def test_catalog_names_are_never_cached_and_never_logged(api_catalog, caplog):
    import logging

    env = api_catalog
    env.app.state.cache.clear()
    with caplog.at_level(logging.INFO, logger="sportatlas.api"):
        env.ok("/clubs", q="Преименуван", snapshot="2025-06-20")
    assert not any("clubs" in str(k) for k in env.app.state.cache._data)
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "GET /clubs 200" in logged and "Преименуван" not in logged and "q=" not in logged and "testclient" not in logged


def test_withheld_name_and_disabling_the_catalog(env_factory):
    """A name on the exclusion list is never shown; switching the flag off clears the table on the next start."""
    from sportatlas_app.etl.bootstrap import run_bootstrap, sync_catalog
    from sportatlas_app.etl.fixture_source import FixtureTransport
    from tests.conftest import ApiEnv, make_settings
    from tests.etl.helpers import bootstrap

    settings, engine = env_factory.make(CATALOG_ENABLED="true")
    settings.processed.mkdir(parents=True, exist_ok=True)
    (settings.processed / "catalog_exclusions.csv").write_text(
        "registration_no,reason\n901-005,name identifies a person\n", encoding="utf-8"
    )
    assert bootstrap(settings, engine)[0] == 0
    env = ApiEnv(settings, engine)
    rows = env.ok("/clubs", snapshot="2025-06-20", page_size="100")["data"]
    withheld = [r for r in rows if r["name_withheld"]]
    assert len(withheld) == 1 and withheld[0]["name"] is None
    assert env.ok("/clubs", snapshot="2025-06-20", q="901-005")["total"] == 0  # a withheld name cannot be found by search
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT display_name FROM catalog.club_name WHERE withheld")).scalars().all()
    assert stored == [""]  # the withheld name is not even stored
    with pytest.MonkeyPatch.context() as mp:
        off = make_settings(mp, env_factory.pg_server, settings.db_name, settings.data_dir, CATALOG_ENABLED="false")
    assert run_bootstrap(off, engine=engine, transport=FixtureTransport()) == 0
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM catalog.club_name")).scalar() == 0
    env_off = ApiEnv(off, engine)
    assert env_off.get("/clubs").status_code == 403 and env_off.ok("/capabilities")["catalog"] is False
    assert sync_catalog(off, engine) == "disabled"
    env.api_engine.dispose()
    env_off.api_engine.dispose()


def test_api_reference_page_is_self_contained(api):
    """The API reference is plain HTML: no script and nothing loaded from another origin."""
    r = api.client.get("/api/docs")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "<script" not in html.lower() and "cdn." not in html and "src=" not in html
    assert "/api/v1/regions" in html and "/api/openapi.json" in html and "RegionsOut" in html
    spec = api.client.get("/api/openapi.json").json()
    assert all("/api/v1/" in p for p in spec["paths"]) and "/api/docs" not in spec["paths"]
    assert all(set(item) == {"get"} for item in spec["paths"].values())  # read-only: GET everywhere
