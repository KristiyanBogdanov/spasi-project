"""Identity rules, deletion matching and snapshot transitions (synthetic records)."""
import pandas as pd
import pytest
from sportatlas.history import compute_transition, prepare
from sportatlas.identity import (build_registration_history, deletion_date_quality, is_placeholder_regno,
                                 match_deletion_records, name_key, resolve_legal_entities)
from sportatlas.normalize import eik_check


def active_row(snapshot, regno, name="СК Синтетичен Едно", seat="гр. Тестово", eik="123456786", regdate="2020-01-15", **kw):
    row = {"snapshot_id": snapshot, "registration_no": regno, "prefix": regno[:3] if regno[3:4] == "-" else None,
           "regno_valid": regno[3:4] == "-", "club_name": name, "seat": seat, "eik": eik, "eik_status": eik_check(eik),
           "registration_date": regdate, "sport_canonical": "тестов спорт", "federation_canonical": "Тестова федерация",
           "settlement_ekatte": "00001", "municipality_code": "TST01", "district_code": "TST", "benefit": "обществена",
           "municipality": "Тестова", "district": "Тестова", "sport": "тестов спорт", "federation_name": "Тестова федерация",
           "benefit_raw": "обществена", "certificate_no": "1/15.01.2020", "federation_admission": "", "osk_membership": ""}
    row.update(kw)
    return row


SNAPS = pd.DataFrame([
    {"snapshot_id": "A_2021-01", "seq": 0, "period_start": "2021-01-01", "period_end": "2021-01-31"},
    {"snapshot_id": "A_2021-02", "seq": 1, "period_start": "2021-02-01", "period_end": "2021-02-28"},
    {"snapshot_id": "A_2021-03", "seq": 2, "period_start": "2021-03-01", "period_end": "2021-03-31"},
])


def test_legal_entity_resolution_rules():
    df = pd.DataFrame([
        active_row("A_2021-01", "900-001", eik="123456786"),
        active_row("A_2021-01", "900-002", eik="47"),            # zero padded -> 000000047 is valid
        active_row("A_2021-01", "900-003", eik=""),              # resolved from the same number later
        active_row("A_2021-02", "900-003", eik="123456786"),
        active_row("A_2021-01", "900-004", eik="1234567890"),    # 10 digits: never becomes an entity id
        active_row("A_2021-01", "900-005", eik="123456789"),     # bad checksum, no other evidence
    ])
    out = resolve_legal_entities(df).set_index(["snapshot_id", "registration_no"])
    assert out.loc[("A_2021-01", "900-001"), "legal_entity_rule"] == "stated_valid"
    assert out.loc[("A_2021-01", "900-002"), "legal_entity_id"] == "000000047"
    assert out.loc[("A_2021-01", "900-003"), "legal_entity_rule"] == "registration_history"
    assert out.loc[("A_2021-01", "900-003"), "legal_entity_id"] == "123456786"
    assert pd.isna(out.loc[("A_2021-01", "900-004"), "legal_entity_id"])
    assert pd.isna(out.loc[("A_2021-01", "900-005"), "legal_entity_id"])  # no fabricated entity


def _records(rows):
    df = pd.DataFrame(rows)
    df["prefix"] = df["registration_no"].str[:3]
    df["sport_canonical"] = "тестов спорт"
    df["deletion_record_id"] = [f"DR{i}" for i in range(len(df))]
    for col, default in (("first_seen_period_end", "2021-03-31"), ("last_seen_period_end", "2021-03-31"), ("in_latest_list", True),
                         ("first_seen", "D_2021-03")):
        if col not in df:
            df[col] = default
    return df


def test_deletion_matching_statuses():
    act = resolve_legal_entities(pd.DataFrame([
        active_row("A_2021-01", "900-001"), active_row("A_2021-02", "900-001"),                       # deleted in Feb
        active_row("A_2021-01", "900-002", name="СК Втори"), active_row("A_2021-02", "900-002", name="СК Втори"),
        active_row("A_2021-03", "900-002", name="СК Втори"),                                           # still active
        active_row("A_2021-01", "900-003", name="СК Трети", seat="гр. Друго"),
        active_row("A_2021-01", "901-001", name="СК Близнак", seat="гр. Тестово"),
        active_row("A_2021-01", "901-002", name="СК Близнак", seat="гр. Тестово"),
        active_row("A_2021-01", "902-001", name="СК Единствен", seat="гр. Тестово"),
    ]))
    hist = build_registration_history(act, SNAPS)
    recs = _records([
        {"registration_no": "900-001", "deletion_date": "2021-02-20", "club_name": "СК „Синтетичен Едно“", "seat": "гр. Тестово"},
        {"registration_no": "900-002", "deletion_date": "2021-01-20", "club_name": "СК Втори", "seat": "гр. Тестово"},
        {"registration_no": "900-003", "deletion_date": "2021-02-20", "club_name": "Съвсем различно име", "seat": "гр. Трето"},
        {"registration_no": "901-000", "deletion_date": "2021-02-20", "club_name": "СК Близнак", "seat": "гр. Тестово"},
        {"registration_no": "902-000", "deletion_date": "2021-02-20", "club_name": "СК Единствен", "seat": "гр. Тестово"},
        {"registration_no": "903-005", "deletion_date": "2021-02-20", "club_name": "СК Непознат", "seat": "гр. Тестово"},
    ])
    res = match_deletion_records(recs, hist, act, SNAPS).set_index("deletion_record_id")
    assert res.loc["DR0", "match_status"] == "confirmed" and res.loc["DR0", "match_rule"] == "regno+name+seat"
    assert res.loc["DR1", "match_status"] == "conflict"  # number still listed as active after the deletion date
    assert res.loc["DR2", "match_status"] == "conflict" and "name_and_seat_differ" in res.loc["DR2", "match_rule"]
    assert res.loc["DR3", "match_status"] == "ambiguous" and res.loc["DR3", "n_candidates"] == 2  # never linked
    assert pd.isna(res.loc["DR3", "matched_registration_no"]) or res.loc["DR3", "matched_registration_no"] is None
    assert res.loc["DR4", "match_status"] == "probable" and res.loc["DR4", "matched_registration_no"] == "902-001"
    assert res.loc["DR5", "match_status"] == "unmatched"
    assert is_placeholder_regno("901-000") and not is_placeholder_regno("901-001")


def test_reinstated_and_implausible_dates():
    act = resolve_legal_entities(pd.DataFrame([
        active_row("A_2021-01", "900-001", regdate="2020-01-15"),
        active_row("A_2021-03", "900-001", regdate="2020-01-15"),            # absent in Feb, back in March
        active_row("A_2021-01", "900-002", name="СК Втори", regdate="2020-06-01"),
        active_row("A_2021-02", "900-002", name="СК Втори", regdate="2020-06-01"),
    ]))
    hist = build_registration_history(act, SNAPS)
    recs = _records([
        {"registration_no": "900-001", "deletion_date": "2021-02-10", "club_name": "СК Синтетичен Едно", "seat": "гр. Тестово",
         "in_latest_list": False, "last_seen_period_end": "2021-02-28", "first_seen_period_end": "2021-02-28"},
        {"registration_no": "900-002", "deletion_date": "2020-06-01", "club_name": "СК Втори", "seat": "гр. Тестово"},
    ])
    res = match_deletion_records(recs, hist, act, SNAPS)
    assert res.loc[0, "match_status"] == "confirmed" and "reinstated" in res.loc[0, "evidence"]
    assert res.loc[1, "match_status"] == "confirmed" and "deletion_date_equals_registration_date" in res.loc[1, "evidence"]
    merged = recs.merge(res, on="deletion_record_id")
    assert deletion_date_quality(merged).tolist() == ["ok", "equals_registration_date"]


def test_sequential_autofill_dates_are_flagged():
    days = pd.date_range("2025-06-20", periods=9).strftime("%Y-%m-%d")
    recs = _records([{"registration_no": f"904-{i:03d}", "deletion_date": d, "club_name": f"СК {i}", "seat": "гр. Тестово"}
                     for i, d in enumerate(days)] +
                    [{"registration_no": "904-100", "deletion_date": "2025-09-01", "club_name": "СК Отделен", "seat": "гр. Тестово"}])
    recs["evidence"] = ""
    q = deletion_date_quality(recs)
    assert (q.iloc[:9] == "sequential_autofill_suspect").all() and q.iloc[9] == "ok"


def test_name_key_ignores_punctuation_and_case():
    assert name_key('СК „Синтетичен-Едно“') == name_key("ск синтетичен едно")


def test_transition_counts_and_balance():
    prev = prepare(resolve_legal_entities(pd.DataFrame([
        active_row("A_2021-01", "900-001"), active_row("A_2021-01", "900-002", name="СК Втори"),
        active_row("A_2021-01", "900-003", name="СК Трети"), active_row("A_2021-01", "17300", name="СК Повреден номер"),
    ])))
    nxt = prepare(resolve_legal_entities(pd.DataFrame([
        active_row("A_2021-02", "900-001", certificate_no="1 / 15.01.2020"),            # raw text change only
        active_row("A_2021-02", "900-002", name="СК Втори", settlement_ekatte="00002"),  # real change
        active_row("A_2021-02", "900-004", name="СК Нов"), active_row("A_2021-02", "900-005", name="СК Нов 2"),
    ])))
    c, detail = compute_transition(prev, nxt)
    assert (c["unchanged"], c["changed"], c["appeared"], c["disappeared"]) == (1, 1, 2, 1)
    assert c["unresolved_prev"] == 1 and c["unresolved_next"] == 0
    assert c["raw_text_changed_only"] == 1 and c["changed_settlement"] == 1
    assert c["balance_ok"] and c["n_next_comparable"] == c["n_prev_comparable"] + c["appeared"] - c["disappeared"]
    assert detail.set_index("registration_no").loc["900-002", "changed_fields"] == "settlement"


def test_transition_rejects_duplicate_keys():
    snap = prepare(resolve_legal_entities(pd.DataFrame([active_row("A_2021-01", "900-001"), active_row("A_2021-01", "900-001")])))
    with pytest.raises(ValueError):
        compute_transition(snap, snap)
