"""Public-export scanner and the optional population parser (synthetic inputs)."""
import pandas as pd
from sportatlas.population import parse_population_workbook, reference_year_for
from sportatlas.privacy import build_sensitive_index, scan_paths, scan_text


def test_scanner_detects_patterns_and_known_values(tmp_path):
    raw = pd.DataFrame({"Представителство": ["Синтетично Лице Примерово"], "Адрес": ["ул. Примерна 1, ет. 2"],
                        "e-mail": ["club@example.invalid"], "Телефон, GSM за контакти": ["0888 123 456"],
                        "Наименование на СК": ["Спортен клуб Синтетичен Пример"], "ЕИК": ["123456786"],
                        "Седалище": ["гр. Тестово"], "Община": ["Тестова"], "наименование на област": ["Тестова област"]})
    index = build_sensitive_index([raw])
    clean = tmp_path / "ok.md"
    clean.write_text("Общо 4487 записа в 28 области; гр. Тестово; 2026-09-25; дял 23.8%.", encoding="utf-8")
    assert scan_paths([clean], index) == []
    leaks = {"email.md": "контакт: club@example.invalid", "phone.md": "тел. 0888 123 456", "person.md": "Представлява се от Синтетично Лице Примерово.",
             "eik.md": "ЕИК 123456786", "club.md": "Спортен клуб Синтетичен Пример е вписан", "addr.md": "адрес ул. Примерна 1, ет. 2"}
    for name, text in leaks.items():
        p = tmp_path / name
        p.write_text(text, encoding="utf-8")
        found = scan_paths([p], index)
        assert found, name
        assert all(text not in str(f) for f in found)  # findings never echo the value
    bad_csv = tmp_path / "t.csv"
    bad_csv.write_text("district_code,eik,records\nTST,1,2\n", encoding="utf-8")
    assert [f["kind"] for f in scan_paths([bad_csv], index)] == ["forbidden_column"]


def test_place_names_in_address_column_are_not_treated_as_sensitive():
    raw = pd.DataFrame({"Адрес": ["гр. Тестово"], "Седалище": ["гр. Тестово"], "Община": ["Тестова"], "наименование на област": ["Тестова"]})
    assert scan_text("Седалище: гр. Тестово", build_sensitive_index([raw])) == []


def _workbook(path, year_rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for year, rows in year_rows.items():
        ws = wb.create_sheet(str(year))
        ws.append([f"НАСЕЛЕНИЕ КЪМ 31.12.{year}"])
        ws.append([None]); ws.append([None]); ws.append(["", "Общо"]); ws.append(["", "всичко", "мъже", "жени"])
        for name, total, bold in rows:
            ws.append([name, total, total // 2, total - total // 2, "-", "-", "-", total])
            if bold:
                ws.cell(ws.max_row, 1).font = Font(bold=True)
    wb.save(path)


def test_population_parser_totals_codes_and_dobrich_rule(tmp_path):
    mun = pd.DataFrame([("DOB28", "Добрич", "DOB"), ("DOB15", "Добрич-селска", "DOB"), ("DOB03", "Балчик", "DOB"),
                        ("SOF46", "Столична", "SOF"), ("SFO07", "Ботевград", "SFO")], columns=["municipality_code", "name", "district_code"])
    dist = pd.DataFrame([("DOB", "Добрич"), ("SOF", "София (столица)"), ("SFO", "София")], columns=["district_code", "name"])
    path = tmp_path / "pop.xlsx"
    _workbook(path, {
        2024: [("Общо за страната", 1500, False), ("Добрич", 400, True), ("Балчик", 100, False), ("Добрич", 80, False), ("Добрич - град", 220, False),
               ("София", 300, True), ("Ботевград", 300, False), ("София (столица)", 800, True), ("Столична", 800, False)],
        2025: [("Общо за страната", 1480, False), ("Добрич", 390, True), ("Балчик", 100, False), ("Добрич - селска", 75, False), ("Добрич", 215, False),
               ("София", 295, True), ("Ботевград", 295, False), ("София (столица)", 795, True), ("Столична", 795, False)],
    })
    rows, checks = parse_population_workbook(path, mun, dist)
    assert checks["sums_match_national"].all() and (checks["duplicate_codes"] == 0).all() and (checks["municipalities_with_code"] == 5).all()
    m = rows[rows["level"] == "municipality"].set_index(["year", "municipality_code"])["population"]
    assert m[(2024, "DOB28")] == 220 and m[(2024, "DOB15")] == 80   # 'Добрич' = rural municipality in 2024
    assert m[(2025, "DOB28")] == 215 and m[(2025, "DOB15")] == 75   # 'Добрич' = city municipality in 2025
    d = rows[rows["level"] == "district"].set_index(["year", "district_code"])["population"]
    assert d[(2024, "SOF")] == 800 and d[(2024, "SFO")] == 300      # the two Sofia districts stay apart
    assert checks.set_index("year").loc[2024, "basis"] == "census_2021_based"


def test_population_reference_year_never_uses_future_data():
    years = [2021, 2022, 2025]
    assert reference_year_for("2026-09-25", years) == 2025
    assert reference_year_for("2022-04-30", years) == 2021
    assert reference_year_for("2022-12-31", years) == 2022
    assert reference_year_for("2019-07-31", years) is None
