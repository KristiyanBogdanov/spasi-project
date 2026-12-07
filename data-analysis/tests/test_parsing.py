"""Parsing, title classification and value-level normalisation (synthetic inputs only)."""
from datetime import date

import pytest
from conftest import ACTIVE_HEADER, synthetic_active_row, to_csv_bytes
from sportatlas.normalize import eik_check, normalize_benefit, parse_registry_date, split_registration_no
from sportatlas.parsing import clean_text, parse_csv_bytes, to_canonical
from sportatlas.titles import ACTIVE, DELETED, OTHER, UNKNOWN, parse_title
from sportatlas.validation import validate_csv_payload


def test_identifiers_are_read_as_text_with_leading_zeros():
    row = synthetic_active_row(1)
    row[0], row[8] = "007-001", "000000047"
    parsed = parse_csv_bytes(to_csv_bytes(ACTIVE_HEADER, [row]))
    df = to_canonical(parsed, ACTIVE)
    assert df.loc[0, "registration_no"] == "007-001" and df.loc[0, "eik"] == "000000047"
    assert parsed.has_bom and parsed.encoding == "utf-8" and parsed.line_terminator == "LF"


def test_multiline_field_is_one_record_and_counted():
    row = synthetic_active_row(1)
    row[4] = "Тестова\nТестова"
    parsed = parse_csv_bytes(to_csv_bytes(ACTIVE_HEADER, [row, synthetic_active_row(2)]))
    assert parsed.records_total == 2 and parsed.multiline_records == 1
    assert parsed.physical_lines == 4  # header + 3 physical lines for 2 records
    assert clean_text(parsed.df.loc[0, "Община"]) == "Тестова Тестова"


def test_broken_rows_are_quarantined_not_silently_dropped():
    good = synthetic_active_row(1)
    data = to_csv_bytes(ACTIVE_HEADER, [good, good[:5], [""] * len(ACTIVE_HEADER), synthetic_active_row(2)])
    parsed = parse_csv_bytes(data)
    assert parsed.records_total == 4
    assert parsed.wrong_width_records == 1 and parsed.blank_records == 1
    assert len(parsed.df) == 2
    assert {q["reason"] for q in parsed.quarantined} == {"wrong_field_count", "blank_record"}
    assert len(parsed.df) + len(parsed.quarantined) == parsed.records_total


def test_double_bom_and_renamed_column_map_to_canonical():
    body = to_csv_bytes(ACTIVE_HEADER, [synthetic_active_row(1)])
    parsed = parse_csv_bytes(b'\xef\xbb\xbf"\xef\xbb\xbf' + body[4:])
    assert parsed.extra_bom_in_header and parsed.header[0] == "Регистрационен № на СК"
    deleted = to_csv_bytes(["Регистрационен № на СК", "Дата заличаване", "Мотиви заличаване", "Наименование на СК",
                            "Седалище", "Спорт/сходни спортове", "Председател"],
                           [["900-001", "01.02.2022", "тест", "СК Синтетичен", "гр. Тестово", "тестов спорт", "Синтетично Лице"]])
    p2 = parse_csv_bytes(deleted)
    assert p2.unknown_columns == [] and "representation" in to_canonical(p2, DELETED).columns


def test_missing_column_is_na_not_empty_string():
    header = [h for h in ACTIVE_HEADER if h != "Телефон, GSM за контакти"]
    row = [v for h, v in zip(ACTIVE_HEADER, synthetic_active_row(1)) if h != "Телефон, GSM за контакти"]
    df = to_canonical(parse_csv_bytes(to_csv_bytes(header, [row])), ACTIVE)
    assert df["phone"].isna().all()  # not applicable in this schema
    assert (df["email"] == "").all()  # present but empty


@pytest.mark.parametrize("value,expected,tag", [
    ("31.10.2023", "2023-10-31", "DD.MM.YYYY"),
    ("2023/10/31", "2023-10-31", "YYYY/MM/DD"),
    ("31-10-23", "2023-10-31", "DD-MM-YY"),
    ("05-06-24", "2024-06-05", "DD-MM-YY"),
    ("", None, "empty"),
    ("31.02.2023", None, "invalid:DD.MM.YYYY"),
    ("19.04.2019 г.", None, "unparsed"),
])
def test_registry_dates(value, expected, tag):
    assert parse_registry_date(value) == (expected, tag)


@pytest.mark.parametrize("value,expected", [
    ("123456786", "valid9"), ("123456789", "bad_checksum"), ("000000047", "valid9"), ("000000000", "valid9"),
    ("", "empty"), ("12345", "short"), ("1234567890", "len10"), ("12345678X", "non_numeric"),
])
def test_eik_check_digit(value, expected):
    assert eik_check(value) == expected


def test_registration_number_and_benefit_rules():
    assert split_registration_no("155-457") == ("155", "457")
    assert split_registration_no("17300") == (None, None)
    assert split_registration_no("19.04.2019 г.") == (None, None)
    assert normalize_benefit("общестевна") == ("обществена", "spelling_variant")
    assert normalize_benefit("ТЗ") == ("ТЗ", "exact")
    assert normalize_benefit("") == ("unknown", "empty")
    assert normalize_benefit("да") == ("unrecognized", "no_rule")  # never guessed


@pytest.mark.parametrize("title,rtype,label,precision,sort_date", [
    ("Регистър на спортните клубове - към 25.09.2026", ACTIVE, "2026-09-25", "day", date(2026, 9, 25)),
    ("Заличени спортни клубове - 02.2025", DELETED, "2025-02", "month", date(2025, 2, 28)),
    ("Регистър на спортните клубове - 02.2020", ACTIVE, "2020-02", "month", date(2020, 2, 29)),
    ("Списък на лицензираните федерации", OTHER, None, None, None),
    ("Спортни клубове - архив", UNKNOWN, None, None, None),
])
def test_titles(title, rtype, label, precision, sort_date):
    info = parse_title(title)
    assert (info.resource_type, info.snapshot_label, info.precision, info.sort_date) == (rtype, label, precision, sort_date)


def test_title_with_two_dates_is_flagged_not_guessed():
    info = parse_title("Регистър на спортните клубове - към 01.02.2026 (качен 05.02.2026)")
    assert info.snapshot_label is None and "multiple_dates_in_title" in info.issues


def test_validator_rejects_wrong_field_count(active_csv):
    data = to_csv_bytes(ACTIVE_HEADER, [synthetic_active_row(1), synthetic_active_row(2)[:10]])
    check = validate_csv_payload(data, ACTIVE)
    assert not check.ok and check.errors == ["rows_with_wrong_field_count:1"]
    assert validate_csv_payload(active_csv(3), ACTIVE).ok
