"""Shared synthetic fixtures. No real registry rows or personal data are used in tests."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

ACTIVE_HEADER = [
    "Регистрационен № на СК", "Дата на регистриране", "Наименование на СК", "Седалище", "Община",
    "наименование на област", "Адрес", "Частна/обществена полза", "ЕИК", "Приет за член в СФ",
    "Телефон, GSM за контакти", "e-mail", "Наименование", "Член на ОСК №", "Представителство",
    "Спорт/сходни спортове", "Удостоверение №",
]
DELETED_HEADER = [
    "Регистрационен № на СК", "Дата заличаване", "Мотиви заличаване", "Наименование на СК", "Седалище",
    "Спорт/сходни спортове", "Представителство",
]


def synthetic_active_row(i: int, sport: str = "тестов спорт", seat: str = "гр. Тестово") -> list[str]:
    return [
        f"900-{i:03d}", "2020/01/15", f"СК Синтетичен {i}", seat, "Тестова", "Тестова област",
        "ул. Примерна 1", "обществена", f"{100000000 + i}", "01.01.2019", "", "",
        "Тестова федерация", "", "Синтетично Лице", sport, f"{i}/15.01.2020",
    ]


def to_csv_bytes(header: list[str], rows: list[list[str]], bom: bool = True) -> bytes:
    import csv
    import io

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    data = buf.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if bom else data


@pytest.fixture
def active_csv():
    def make(n: int = 5, start: int = 1) -> bytes:
        return to_csv_bytes(ACTIVE_HEADER, [synthetic_active_row(i) for i in range(start, start + n)])

    return make
