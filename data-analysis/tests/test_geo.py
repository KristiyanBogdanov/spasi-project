"""Geographic matching rules on a small synthetic classifier."""
import pandas as pd
from sportatlas.geo import Ekatte, match_location, match_seat_only, norm_municipality, norm_name, parse_seat


def make_ekatte() -> Ekatte:
    sett = pd.DataFrame([
        # ekatte, type, name, municipality, district
        ("00001", "гр.", "София", "SOF46", "SOF"),
        ("00002", "с.", "Абланица", "BLG52", "BLG"),
        ("00003", "с.", "Абланица", "LOV18", "LOV"),
        ("00004", "с.", "Абланица", "LOV99", "LOV"),  # same name twice inside one district
        ("00005", "гр.", "Бяла", "VAR05", "VAR"),
        ("00006", "гр.", "Бяла", "RSE04", "RSE"),
        ("00007", "гр.", "Ботевград", "SFO07", "SFO"),
        ("00008", "с.", "Градина", "VTR26", "VTR"),
    ], columns=["ekatte", "type", "name", "municipality_code", "district_code"])
    sett["name_norm"] = sett["name"].map(norm_name)
    sett["historical_name"] = False
    old = pd.DataFrame([{"ekatte": "00008", "type": "с.", "name": "Стефан Стамболово", "municipality_code": "VTR26",
                         "district_code": "VTR", "name_norm": norm_name("Стефан Стамболово"), "historical_name": True}])
    sett = pd.concat([sett, old], ignore_index=True)
    mun = pd.DataFrame([("SOF46", "Столична", "SOF"), ("BLG52", "Хаджидимово", "BLG"), ("LOV18", "Ловеч", "LOV"),
                        ("LOV99", "Тетевен", "LOV"), ("VAR05", "Бяла", "VAR"), ("RSE04", "Бяла", "RSE"),
                        ("SFO07", "Ботевград", "SFO"), ("VTR26", "Полски Тръмбеш", "VTR")],
                       columns=["municipality_code", "name", "district_code"])
    mun["name_norm"] = mun["name"].map(norm_name)
    dist = pd.DataFrame([("SOF", "София (столица)"), ("SFO", "София"), ("BLG", "Благоевград"), ("LOV", "Ловеч"),
                         ("VAR", "Варна"), ("RSE", "Русе"), ("VTR", "Велико Търново")], columns=["district_code", "name"])
    dist["name_norm"] = dist["name"].map(norm_name)
    return Ekatte(sett, mun, dist, version="synthetic", data_as_of="")


def test_exact_match_and_sofia_districts_are_distinct():
    ek = make_ekatte()
    r = match_location(ek, "гр. София", "Столична", "София-град")
    assert (r["settlement_ekatte"], r["municipality_code"], r["district_code"], r["geo_method"]) == ("00001", "SOF46", "SOF", "exact")
    r2 = match_location(ek, "гр. Ботевград", "Ботевград", "София-област")
    assert r2["district_code"] == "SFO" and r2["geo_method"] == "exact"
    assert ek.district_code("София") == (None, "ambiguous")  # bare 'София' is never guessed


def test_duplicate_settlement_names_need_confirming_context():
    ek = make_ekatte()
    assert match_location(ek, "с. Абланица", "Хаджидимово", "Благоевград")["settlement_ekatte"] == "00002"
    # same name twice in the district and an unusable municipality -> no settlement code, district only
    r = match_location(ek, "с. Абланица", "", "Ловеч")
    assert r["settlement_ekatte"] is None and r["geo_level"] == "district" and "settlement_ambiguous" in r["geo_flags"]
    # the municipality resolves it
    assert match_location(ek, "с. Абланица", "Тетевен", "Ловеч")["settlement_ekatte"] == "00004"
    # 'Бяла' exists as a municipality in two districts: the district decides
    assert match_location(ek, "гр. Бяла", "Бяла", "Русе")["municipality_code"] == "RSE04"
    assert match_location(ek, "гр. Бяла", "Бяла", "Варна")["municipality_code"] == "VAR05"


def test_rule_based_corrections_are_flagged():
    ek = make_ekatte()
    r = match_location(ek, "гр. Ботевград", "Ботевград", "София-град")  # wrong district stated
    assert r["district_code"] == "SFO" and r["geo_method"] == "settlement+municipality" and "district_corrected" in r["geo_flags"]
    r = match_location(ek, "гр. София", "Столи(на", "София-град")  # typo in municipality
    assert r["municipality_code"] == "SOF46" and r["geo_method"] == "settlement+district" and "municipality_corrected" in r["geo_flags"]
    r = match_location(ek, "гр. София", "", "София-град")
    assert "municipality_empty_filled" in r["geo_flags"]


def test_unknown_stays_unknown_and_levels_degrade_gracefully():
    ek = make_ekatte()
    r = match_location(ek, "кв. Примерен", "Столична", "София-град")
    assert r["settlement_ekatte"] is None and r["geo_level"] == "municipality" and "seat_is_not_a_settlement" in r["geo_flags"]
    r = match_location(ek, "гр. Несъществуващ", "Няма такава", "Няма такава")
    assert r["geo_level"] == "unknown" and r["district_code"] is None
    r = match_location(ek, "гр. София", "Ловеч", "Ловеч")  # seat contradicts both other levels
    assert r["settlement_ekatte"] is None and r["municipality_code"] == "LOV18" and "seat_conflicts_with_stated_area" in r["geo_flags"]


def test_historical_name_and_text_normalisation():
    ek = make_ekatte()
    r = match_location(ek, "с. Стефан Стамболово", "Полски Тръмбеш", "Велико Търново")
    assert r["settlement_ekatte"] == "00008" and "historical_settlement_name" in r["geo_flags"]
    assert parse_seat("ГР. София") == ("гр.", "софия", "settlement")
    assert parse_seat("София") == (None, "софия", "no_type")
    assert parse_seat("") == (None, "", "empty")
    assert norm_municipality("Пловдив Пловдив") == "пловдив" and norm_municipality("Трявна,") == "трявна"
    assert norm_name("Добрич - селска") == "добрич-селска"


def test_seat_only_matching_requires_national_uniqueness():
    ek = make_ekatte()
    assert match_seat_only(ek, "гр. София")["settlement_ekatte"] == "00001"
    amb = match_seat_only(ek, "с. Абланица")
    assert amb["settlement_ekatte"] is None and amb["geo_level"] == "unknown" and amb["geo_flags"].startswith("ambiguous_name:3")
    assert match_seat_only(ek, "София")["geo_level"] == "unknown"  # no settlement type -> not matched by name alone
