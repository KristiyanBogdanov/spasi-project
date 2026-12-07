"""Business rules BR-01..BR-14 checked against the independent, hand-checkable truth of the fixture."""

from __future__ import annotations

import math

from sportatlas_app.etl import fixture_source as fx

LABELS = [v[0] for v in fx.ACTIVE_VERSIONS[: fx.BASE_ACTIVE]]


def truth(api, label):
    return api.world.truth(LABELS.index(label))


def test_kpis_match_truth_for_every_version(api):
    """BR-01, BR-02, BR-03, BR-04: counts, distinct entities, diversity and reach - all from the data."""
    for label in LABELS:
        t = truth(api, label)
        k = api.ok("/overview", snapshot=label)["data"]["kpis"]
        assert k["registrations"] == len(t)
        assert k["entities"] == len({r["entity"] for r in t if r["entity"]})
        assert k["entities_unknown"] == sum(1 for r in t if not r["entity"])
        assert k["diversity"] == len({r["sport"] for r in t if r["sport"] != "s000"})
        assert k["federations"] == len({r["federation"] for r in t if r["federation"] != "000"})
        assert k["reach_municipalities"] == len({r["municipality"] for r in t if r["municipality"]})
        assert k["reach_districts"] == len({r["district"] for r in t if r["district"]})
        assert k["unknown_municipality_records"] == sum(1 for r in t if r["municipality"] is None)
        assert k["municipalities_total"] == len(fx.MUNICIPALITIES)
        assert k["municipalities_without"] == len(fx.MUNICIPALITIES) - k["reach_municipalities"]
        assert k["unresolved_records"] == sum(1 for r in t if r["regno"] is None)


def test_double_registration_is_one_entity_overall_but_one_in_each_category(api):
    """AC-04: two rows of one legal entity under two federations are never summed to two entities."""
    label = "2025-06-20"
    foot = api.ok("/compare", kind="federation", ids="901,905", snapshot=label)
    by = {r["id"]: r["values"] for r in foot["data"]}
    t = truth(api, label)
    shared = {r["entity"] for r in t if r["federation"] == "901"} & {r["entity"] for r in t if r["federation"] == "905"}
    assert len(shared) == 1
    for fed in ("901", "905"):
        assert by[fed]["entities"] == len({r["entity"] for r in t if r["federation"] == fed and r["entity"]})
    both = api.ok("/regions/district/TSA", snapshot=label, federation="901,905")["data"]["kpis"]
    rows = [r for r in t if r["federation"] in ("901", "905") and r["district"] == "TSA"]
    assert both["registrations"] == len(rows)
    assert both["entities"] == len({r["entity"] for r in rows if r["entity"]})
    union = api.ok("/history", metric="entities", federation="901,905", **{"from": label, "to": label})["data"]["series"][0][
        "points"
    ][0]["value"]
    assert union == len({r["entity"] for r in t if r["federation"] in ("901", "905") and r["entity"]})
    assert union == by["901"]["entities"] + by["905"]["entities"] - 1  # overlapping groups are not added up


def test_invalid_identifier_never_becomes_an_entity(api):
    """BR-02: an invalid check digit and a ten-digit value are counted apart, never as legal entities."""
    k = api.ok("/regions/district/TSA", snapshot="2025-06-20", federation="903")["data"]["kpis"]
    t = [r for r in truth(api, "2025-06-20") if r["federation"] == "903" and r["district"] == "TSA"]
    assert k["entities_unknown"] == 2 == sum(1 for r in t if not r["entity"])
    assert k["entities"] == len(t) - 2


def test_combined_category_is_one_category(api):
    """BR-03 / AC-05: a combined category is never split by commas."""
    sports = {s["id"]: s for s in api.ok("/sports", snapshot="2025-06-20")["data"]}
    assert sports["s903"]["name"] == "плуване, водна топка"
    one = api.ok("/history", metric="diversity", sport="s903", **{"from": "2025-06-20", "to": "2025-06-20"})
    assert one["data"]["series"][0]["points"][0]["value"] == 1
    # diversity respects the applied filters: one selected category can never give more than one
    table = api.ok("/regions", level="district", metric="diversity", sport="s903", snapshot="2025-06-20")
    assert max(r["value"] for r in table["data"]) == 1


def test_scope_change_is_flagged_and_labels_follow_the_version(api):
    """AC-05 / §18.4: the wider scope is not written back in time."""
    prof = api.ok("/sports/s902", snapshot="2025-03-10")
    assert prof["data"]["name"] == "тенис" and prof["data"]["canonical_name"] == fx.TENNIS_NEW_LABEL
    assert prof["data"]["comparability"] == "scope_changed" and prof["data"]["label_changed_at"]["label"] == "2025-06-20"
    assert "scope_change" in [w["code"] for w in prof["warnings"]]
    assert [n["label"] for n in prof["data"]["name_history"]] == ["тенис", fx.TENNIS_NEW_LABEL]
    later = api.ok("/sports/s902", snapshot="2025-06-20")
    assert later["data"]["name"] == fx.TENNIS_NEW_LABEL
    dims = {s["id"]: s for s in api.ok("/dimensions", snapshot="2025-01")["data"]["sports"]}
    assert dims["s902"]["name"] == "тенис" and dims["s902"]["comparability"] == "scope_changed"


def test_federations_with_the_same_name_are_never_merged(api):
    """FR-S03: the same name under two prefixes stays two federations; the category links them."""
    old = api.ok("/federations/904", snapshot="2022-01")["data"]
    new = api.ok("/federations/944", snapshot="2025-06-20")["data"]
    assert old["prefix"] == "904" and new["prefix"] == "944" and old["canonical_name"] == new["canonical_name"]
    assert [f["id"] for f in old["same_name_federations"]] == ["944"]
    assert old["sport"]["id"] == new["sport"]["id"] == "s904"
    assert old["kpis"]["registrations"] == 10 and new["kpis"]["registrations"] == 9
    assert api.ok("/federations/904", snapshot="2025-06-20")["data"]["present_in_snapshot"] is False
    sport = api.ok("/sports/s904", snapshot="2025-06-20")["data"]
    assert sport["prefixes"] == ["904", "944"]
    assert {f["id"]: f["registrations"] for f in sport["federations"]} == {"944": 9, "904": 0}


def test_regions_keep_zero_and_unknown_apart(api):
    """BR-04 / FR-A07 / AC-02: every unit is listed; unknown geography is never a zero territory."""
    for label in ("2022-01", "2025-06-20"):
        t = truth(api, label)
        d = api.ok("/regions", level="municipality", snapshot=label)
        assert len(d["data"]) == len(fx.MUNICIPALITIES)
        unknown = sum(1 for r in t if r["municipality"] is None)
        assert d["unknown_geography_records"] == unknown == d["unknown"]["records"]
        assert sum(r["value"] for r in d["data"]) + unknown == d["totals"]["registrations"] == len(t)
        for row in d["data"]:
            n = sum(1 for r in t if r["municipality"] == row["code"])
            assert row["value"] == n
            assert row["status"] == ("observed" if n else ("zero_with_unknown" if unknown else "zero"))
        assert math.isclose(sum(r["share"] for r in d["data"]) + 100 * unknown / len(t), 100.0)
    never = [r for r in api.ok("/regions", level="municipality", snapshot="2025-06-20")["data"] if r["code"] == "TSC02"][0]
    assert never["value"] == 0 and never["status"] == "zero_with_unknown"
    assert "unknown_geography_present" in [
        w["code"] for w in api.ok("/regions", level="municipality", snapshot="2025-06-20")["warnings"]
    ]


def test_nested_territories_and_district_restriction(api):
    label = "2025-06-20"
    t = truth(api, label)
    d = api.ok("/regions", level="municipality", district="TSC", snapshot=label)
    assert {r["code"] for r in d["data"]} == {"TSC01", "TSC02"}
    district_rows = [r for r in t if r["district"] == "TSC"]
    assert d["totals"]["registrations"] == len(district_rows)
    assert d["unknown_geography_records"] == sum(1 for r in district_rows if r["municipality"] is None) == 1
    prof = api.ok("/regions/district/TSC", snapshot=label)["data"]
    assert prof["kpis"]["registrations"] == len(district_rows) and prof["unknown_geography_records"] == 1
    assert [m["code"] for m in prof["municipalities"]] == ["TSC01", "TSC02"]
    mun = api.ok("/regions/municipality/TSC01", snapshot=label)["data"]
    assert mun["parent"] == {"code": "TSC", "name": "Гама тестова"}


def test_share_uses_the_selection_as_denominator_and_null_for_zero(api):
    """BR-05: the denominator is the selection before grouping; zero denominator -> null."""
    label = "2025-06-20"
    t = truth(api, label)
    foot = api.ok("/sports", snapshot=label, level="municipality", region="TSB02")
    rows = [r for r in t if r["municipality"] == "TSB02"]
    by = {r["id"]: r for r in foot["data"]}
    assert foot["denominator"] == len(rows)
    assert math.isclose(by["s901"]["share"], 100 * sum(1 for r in rows if r["sport"] == "s901") / len(rows))
    empty = api.ok("/sports", snapshot=label, level="municipality", region="TSC02")
    assert empty["denominator"] == 0 and all(r["share"] is None and r["registrations"] == 0 for r in empty["data"])


def test_zero_to_n_has_a_difference_but_no_relative_change(api):
    """BR-07 / AC-07: 0 -> N gives delta N and a null percent, never infinity or 100%."""
    d = api.ok("/regions", level="municipality", snapshot="2025-03-10", b="2025-06-20", sport="s901")
    row = [r for r in d["data"] if r["code"] == "TSB02"][0]
    assert (row["a"], row["b"], row["delta"], row["delta_pct"], row["delta_pct_status"]) == (0, 3, 3, None, "not_applicable")
    stay = [r for r in d["data"] if r["code"] == "TSC02"][0]
    assert (stay["a"], stay["b"], stay["delta"], stay["delta_pct"]) == (0, 0, 0, None)
    cmp_ = api.ok("/compare", kind="municipality", ids="TSB02,TSA01", a="2025-03-10", b="2025-06-20", sport="s901")
    c = {r["id"]: r["changes"]["registrations"] for r in cmp_["data"]}
    assert c["TSB02"]["delta"] == 3 and c["TSB02"]["delta_pct"] is None and c["TSB02"]["delta_pct_status"] == "not_applicable"
    assert c["TSA01"]["delta_pct_status"] == "ok"
    assert (
        "Infinity"
        not in api.get("/compare", kind="municipality", ids="TSB02,TSA01", a="2025-03-10", b="2025-06-20", sport="s901").text
    )


def _diff(a, b):
    ka = {r["regno"]: r for r in a if r["regno"]}
    kb = {r["regno"]: r for r in b if r["regno"]}
    fields = ("name", "settlement", "municipality", "district", "sport", "entity", "benefit", "registration_date")
    changed = sum(1 for k in ka.keys() & kb.keys() if any(ka[k][f] != kb[k][f] for f in fields))
    return {
        "appeared": len(kb.keys() - ka.keys()),
        "disappeared": len(ka.keys() - kb.keys()),
        "changed": changed,
        "unchanged": len(ka.keys() & kb.keys()) - changed,
    }


def test_transitions_between_any_two_versions_use_end_states(api):
    """BR-06 / FR-H04 / AC-07: end states only, balance holds, unresolved rows are apart."""
    for a, b in (("2021-11", "2021-12"), ("2022-01", "2025-01"), ("2021-11", "2025-06-20"), ("2025-01", "2025-06-20")):
        d = api.ok("/transitions", a=a, b=b)["data"]
        ta, tb = truth(api, a), truth(api, b)
        want = _diff(ta, tb)
        assert {k: d[k] for k in want} == want, (a, b)
        assert d["n_a"] == len(ta) and d["n_b"] == len(tb) and d["net_change"] == len(tb) - len(ta)
        assert d["moved_in"] == d["moved_out"] == 0 and d["balance_ok"] is True
        assert d["unresolved_a"] == sum(1 for r in ta if r["regno"] is None)
        assert d["unresolved_b"] == sum(1 for r in tb if r["regno"] is None)
    gap = api.ok("/transitions", a="2022-01", b="2025-01")
    assert gap["data"]["gap"] is True and "gap_in_range" in [w["code"] for w in gap["warnings"]]
    # a rename and a seat move are canonical changes; they are reported by field
    fields = api.ok("/transitions", a="2025-01", b="2025-03-10")["data"]["changed_by_field"]
    assert fields["name"] == 1 and fields["settlement"] == 1 and fields["municipality"] == 1 and fields["district"] == 1


def test_transition_with_a_region_filter_separates_moves_from_appearances(api):
    """§9.5: a number that exists in both versions but enters or leaves the selection is 'moved'."""
    out = api.ok("/transitions", a="2025-01", b="2025-03-10", level="district", region="TSA")["data"]
    inn = api.ok("/transitions", a="2025-01", b="2025-03-10", level="district", region="TSB")["data"]
    assert out["moved_out"] == 1 and out["moved_in"] == 0 and inn["moved_in"] == 1 and inn["moved_out"] == 0
    assert out["balance_ok"] and inn["balance_ok"]
    ta, tb = truth(api, "2025-01"), truth(api, "2025-03-10")
    all_b = {r["regno"] for r in tb}
    gone = [r for r in ta if r["district"] == "TSA" and r["regno"] not in all_b]
    assert out["disappeared"] == len(gone)
    assert out["n_b"] == out["n_a"] + out["appeared"] + out["moved_in"] - out["disappeared"] - out["moved_out"]


def test_consecutive_transitions_flag_gaps(api):
    d = api.ok("/transitions/consecutive")["data"]
    assert [(t["a"]["label"], t["b"]["label"]) for t in d] == list(zip(LABELS, LABELS[1:]))
    assert [t["gap"] for t in d] == [False, False, True, False, True]
    assert all(t["balance_ok"] for t in d)


def test_history_has_no_interpolation_and_years_without_versions_are_null(api):
    """BR-08 / FR-H03 / AC-03: missing periods are null; a year is its last version, with its exact label."""
    h = api.ok("/history", metric="registrations")
    pts = h["data"]["series"][0]["points"]
    assert [p["label"] for p in pts] == LABELS
    assert [p["value"] for p in pts] == [len(truth(api, label)) for label in LABELS]
    assert [g["from_label"] + ">" + g["to_label"] for g in h["data"]["gap_intervals"]] == [
        "2022-01>2025-01",
        "2025-03-10>2025-06-20",
    ]
    assert (
        "2022-02" in h["data"]["missing_months"]
        and "2024-12" in h["data"]["missing_months"]
        and "2025-02" in h["data"]["missing_months"]
    )
    assert "month_precision" in pts[0]["flags"] and pts[-1]["precision"] == "day"
    y = api.ok("/history", metric="registrations", granularity="year")["data"]["series"][0]["points"]
    assert [p["period"] for p in y] == ["2021", "2022", "2023", "2024", "2025"]
    assert [p["label"] for p in y] == ["2021-12", "2022-01", None, None, "2025-06-20"]
    assert y[2]["value"] is None and y[2]["status"] == "no_observation" and y[3]["value"] is None
    assert "not_year_end" in y[1]["flags"] and "incomplete_current_year" in y[4]["flags"]
    assert y[1]["value"] == len(truth(api, "2022-01"))  # the last version of 2022 is January, not December


def test_history_series_by_dimension(api):
    t_by = {label: truth(api, label) for label in LABELS}
    reg = api.ok("/history", metric="registrations", dim="region", level="municipality", series="TSA01,TSB02")["data"]["series"]
    for s in reg:
        assert [p["value"] for p in s["points"]] == [
            sum(1 for r in t_by[label] if r["municipality"] == s["id"]) for label in LABELS
        ]
    sp = api.ok("/history", metric="reach_municipalities", dim="sport", series="s901,s904")["data"]["series"]
    for s in sp:
        assert [p["value"] for p in s["points"]] == [
            len({r["municipality"] for r in t_by[label] if r["sport"] == s["id"] and r["municipality"]}) for label in LABELS
        ]
    fed = api.ok("/history", metric="entities", dim="federation", series="904,944", level="district", region="TSA")["data"][
        "series"
    ]
    by = {s["id"]: [p["value"] for p in s["points"]] for s in fed}
    assert by["904"][:3] == [5, 5, 5] and by["904"][3:] == [0, 0, 0]  # a real zero where the version exists
    assert by["944"][:3] == [0, 0, 0] and by["944"][3] == 5


def test_registration_events_are_deduplicated_by_number(api):
    """BR-09: one event per observed number; periods without versions are marked as partially observed."""
    d = api.ok("/events", type="registrations", granularity="year")["data"]
    numbers = {}
    for k in range(fx.BASE_ACTIVE):
        for r in api.world.truth(k):
            if r["regno"]:
                numbers[r["regno"]] = r["registration_date"]
    assert d["totals"]["registration_numbers"] == len(numbers) and d["totals"]["undated"] == 0
    by_year = {}
    for date in numbers.values():
        by_year[date[:4]] = by_year.get(date[:4], 0) + 1
    got = {p["period"]: p["value"] for p in d["points"]}
    assert {y: got[y] for y in by_year} == by_year
    cov = {p["period"]: p["coverage"] for p in d["points"]}
    assert cov["2019"] == "before_first_snapshot" and cov["2023"] == "partially_observed"
    month = api.ok("/events", type="registrations", granularity="month", **{"from": "2021-11", "to": "2022-02"})["data"]["points"]
    assert [p["coverage"] for p in month] == ["covered_by_snapshots"] * 3 + ["partially_observed"]
    region = api.ok("/events", type="registrations", granularity="year", level="district", region="TSC")["data"]["totals"]
    assert 0 < region["registration_numbers"] < len(numbers)


def test_deletion_events_are_unique_records_with_quality_flags(api):
    """BR-10 / FR-H06 / AC-06: lists are not summed; unreliable dates stay out of the series but not of the totals."""
    d = api.ok("/events", type="deletions", granularity="year")["data"]
    assert d["totals"] == {
        "all_unique": 15,
        "in_latest_list": 15,
        "reliable_date": 6,
        "unreliable_date": 9,
        "placeholder_number": 2,
    }
    assert sum(p["value"] for p in d["points"]) == 6
    assert {b["id"]: b["records"] for b in d["by_date_quality"]} == {
        "sequential_autofill_suspect": 8,
        "ok": 6,
        "equals_registration_date": 1,
    }
    assert sum(b["records"] for b in d["by_match_status"]) == 15 and sum(b["records"] for b in d["by_reason_category"]) == 15
    assert d["lists"] == {"count": 2, "first_label": "2025-03-10", "latest_label": "2025-06-20"}
    chess = api.ok("/events", type="deletions", sport="s904")["data"]["totals"]
    assert chess["all_unique"] == 11 and chess["reliable_date"] == 3
    text = api.get("/events", type="deletions").text
    for banned in ("rate", "closed", "закрит"):
        assert banned not in text.lower()
    assert api.get("/events", type="deletions", level="district", region="TSA").status_code == 422


def test_compare_context_rows_are_separate_and_not_summed(api):
    """FR-C02 / AC-09: nested territories are context, never part of a sum or a share of a sum."""
    label = "2025-06-20"
    t = truth(api, label)
    d = api.ok("/compare", kind="municipality", ids="TSA01,TSA02,TSB01", snapshot=label, context="true")
    roles = [(r["role"], r["kind"], r["id"]) for r in d["data"]]
    assert roles == [
        ("target", "municipality", "TSA01"),
        ("target", "municipality", "TSA02"),
        ("target", "municipality", "TSB01"),
        ("context", "district", "TSA"),
        ("context", "district", "TSB"),
        ("context", "country", None),
    ]
    country = d["data"][-1]["values"]
    assert country["registrations"] == len(t) == d["denominator"]["a"]
    for r in d["data"][:3]:
        n = sum(1 for x in t if x["municipality"] == r["id"])
        assert r["values"]["registrations"] == n and math.isclose(r["values"]["share"], 100 * n / len(t))
    assert d["data"][3]["values"]["registrations"] == sum(1 for x in t if x["district"] == "TSA")
    no_ctx = api.ok("/compare", kind="municipality", ids="TSA01,TSA02", snapshot=label)
    assert all(r["role"] == "target" for r in no_ctx["data"])
    sport = api.ok("/compare", kind="sport", ids="s901,s902", snapshot=label, level="district", region="TSB", context="true")
    assert sport["data"][-1]["kind"] == "selection"
    assert (
        sport["data"][-1]["values"]["registrations"] == sum(1 for x in t if x["district"] == "TSB") == sport["denominator"]["a"]
    )


def test_incompatible_filters_give_zero_not_a_silently_changed_selection(api):
    """SRS 2: an incompatible combination returns zeros and the filters that were really applied."""
    d = api.ok("/regions", level="district", snapshot="2025-06-20", sport="s902", federation="901")
    assert d["totals"]["registrations"] == 0 and all(r["value"] == 0 for r in d["data"])
    assert d["filters"]["sports"] == ["s902"] and d["filters"]["federations"] == ["901"]
