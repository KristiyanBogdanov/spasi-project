"""Synthetic data source: a small invented "portal" and an invented reference geography.

Everything here is made up and obviously synthetic (test districts, numbered clubs, generated
identifiers). The same generator feeds ``BOOTSTRAP_SOURCE=fixture``, the automated tests and the
failure demonstrations. Fixture geography is never presented as a real map.

The module also returns the *truth* (canonical rows per version) so tests can check aggregates
against an independent, hand-checkable model instead of constants.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

DISTRICTS = [("TSA", "Алфа тестова"), ("TSB", "Бета тестова"), ("TSC", "Гама тестова")]
MUNICIPALITIES = [
    ("TSA01", "Алфаград", "TSA"),
    ("TSA02", "Долна Алфа", "TSA"),
    ("TSA03", "Горна Алфа", "TSA"),
    ("TSB01", "Бетаград", "TSB"),
    ("TSB02", "Долна Бета", "TSB"),
    ("TSC01", "Гамаград", "TSC"),
    ("TSC02", "Долна Гама", "TSC"),
]
SETTLEMENTS = [  # ekatte, type, name, municipality
    ("90001", "гр.", "Алфаград", "TSA01"),
    ("90002", "с.", "Алфино", "TSA01"),
    ("90003", "с.", "Долна Алфа", "TSA02"),
    ("90004", "с.", "Еднаквово", "TSA02"),
    ("90005", "с.", "Горна Алфа", "TSA03"),
    ("90006", "гр.", "Бетаград", "TSB01"),
    ("90007", "с.", "Долна Бета", "TSB02"),
    ("90008", "с.", "Еднаквово", "TSB02"),
    ("90009", "гр.", "Гамаград", "TSC01"),
    ("90010", "с.", "Долна Гама", "TSC02"),
]
OLD_NAME = {"90002": "Старо Алфино"}  # name used in the 2022 archive (historical alias)
MUN_NAME = {c: n for c, n, _ in MUNICIPALITIES}
MUN_DISTRICT = {c: d for c, _, d in MUNICIPALITIES}
DISTRICT_NAME = dict(DISTRICTS)
SETTLEMENT = {e: (t, n, m) for e, t, n, m in SETTLEMENTS}

FEDERATIONS = {  # prefix -> (federation name, sport label)
    "901": ("Тестова федерация по футбол", "футбол"),
    "902": ("Тестова федерация по тенис", "тенис"),
    "903": ("Тестова федерация по плувни спортове", "плуване, водна топка"),
    "904": ("Тестова федерация по шахмат", "шахмат"),
    "944": ("Тестова федерация по шахмат", "шахмат"),
    "905": ("Тестова многоспортова федерация", "спорт за всички"),
}
TENNIS_NEW_LABEL = "тенис, падел, пикълбол"
TENNIS_NEW_FROM = 5  # version index from which prefix 902 carries the wider label

# (label, precision, schema generation); index = version number
ACTIVE_VERSIONS = [
    ("2021-11", "month", "A1"),
    ("2021-12", "month", "A1"),
    ("2022-01", "month", "A1"),
    ("2025-01", "month", "A2"),
    ("2025-03-10", "day", "A3"),
    ("2025-06-20", "day", "A3"),
    ("2025-09-15", "day", "A3"),  # only with the "new_snapshot" scenario
]
BASE_ACTIVE = 6
DELETED_VERSIONS = [("2025-03-10", "D2"), ("2025-06-20", "D2"), ("2025-09-15", "D2")]
BASE_DELETED = 2

A_COLUMNS = [
    "Регистрационен № на СК",
    "Дата на регистриране",
    "Наименование на СК",
    "Седалище",
    "Община",
    "наименование на област",
    "Адрес",
    "Частна/обществена полза",
    "ЕИК",
    "Приет за член в СФ",
    "Телефон, GSM за контакти",
    "e-mail",
    "Наименование",
    "Член на ОСК №",
    "Представителство",
    "Спорт/сходни спортове",
    "Удостоверение №",
]
A1_COLUMNS = [c for c in A_COLUMNS if c != "Телефон, GSM за контакти"]
D_COLUMNS = [
    "Регистрационен № на СК",
    "Дата заличаване",
    "Мотиви заличаване",
    "Наименование на СК",
    "Седалище",
    "Спорт/сходни спортове",
    "Представителство",
]
FIXTURE_NOTES = {
    "sports": [
        {
            "prefix": "902",
            "raw_value": "тенис",
            "canonical_value": TENNIS_NEW_LABEL,
            "classification": "scope_changed",
            "note": "Синтетичен пример: категорията е разширена; по-широкият обхват не се приписва назад.",
        }
    ],
    "federations": [],
}


def eik9(n: int) -> str:
    """A syntactically valid 9-digit identifier from a counter (synthetic, in the 9xxxxxxxx range)."""
    base = f"{900000000 // 10 + n:08d}"
    digits = [int(c) for c in base]
    r = sum(d * w for d, w in zip(digits, range(1, 9))) % 11
    if r == 10:
        r = sum(d * w for d, w in zip(digits, range(3, 11))) % 11
        if r == 10:
            r = 0
    return base + str(r)


def bad_eik9(n: int) -> str:
    good = eik9(n)
    return good[:8] + str((int(good[8]) + 1) % 10)


@dataclass
class Club:
    regno: str
    prefix: str
    settlement: str  # ekatte or a special key: "nonsettlement" | "districtonly"
    eik: str
    reg_date: str  # ISO
    start: int = 0
    end: int | None = None  # last version index in which the club is present
    benefit: str = "обществена"
    name: str = ""
    changes: dict[int, dict] = field(default_factory=dict)  # version index -> {field: value}
    eik_by_version: dict[int, str] = field(default_factory=dict)

    def state(self, k: int) -> dict | None:
        if k < self.start or (self.end is not None and k > self.end):
            return None
        st = {
            "name": self.name or f"СК Синтетичен {self.regno}",
            "settlement": self.settlement,
            "benefit": self.benefit,
            "eik": self.eik_by_version.get(k, self.eik),
        }
        for idx in sorted(self.changes):
            if idx <= k:
                st.update(self.changes[idx])
        return st


def build_clubs() -> list[Club]:
    clubs: list[Club] = []
    n = 0

    def add(prefix: str, seq: int, settlement: str, start: int = 0, **kw) -> Club:
        nonlocal n
        n += 1
        year = 2019 + (seq % 3)
        club = Club(
            regno=f"{prefix}-{seq:03d}",
            prefix=prefix,
            settlement=settlement,
            eik=eik9(n),
            reg_date=f"{year}-{1 + seq % 12:02d}-{1 + (seq * 7) % 27:02d}",
            start=start,
            **kw,
        )
        clubs.append(club)
        return club

    # 901 football: 30 numbers
    plan = ["90001"] * 10 + ["90002"] * 2 + ["90003"] * 3 + ["90004"] + ["90005"] * 2 + ["90006"] * 8 + ["90009"] * 4
    for i, s in enumerate(plan, start=1):
        add("901", i, s, start=0 if i % 5 else 1)
    for i in (31, 32, 33):  # appear later in a municipality that had no football: 0 -> N
        add("901", i, "90007", start=5)
    add("901", 34, "90001", start=6)  # only in the optional newest version
    # 902 tennis: 12 numbers
    for i, s in enumerate(["90001"] * 6 + ["90006"] * 4 + ["90009"] * 2, start=1):
        add("902", i, s, start=0 if i % 4 else 2)
    # 903 swimming (combined category): 8 numbers
    for i, s in enumerate(["90001"] * 4 + ["90006"] * 2 + ["90003"] * 2, start=1):
        add("903", i, s)
    # 904 chess under the old licence: versions 0..2 only
    chess = []
    for i, s in enumerate(["90001"] * 5 + ["90006"] * 3 + ["90009"] * 2, start=1):
        chess.append(add("904", i, s, end=2))
    # 944 chess under the new prefix from version 3: eight of the same legal entities come back
    for i, old in enumerate(chess[:8], start=1):
        c = add("944", i, old.settlement, start=3)
        c.eik = old.eik
        c.name = f"СК Синтетичен {old.regno}"  # the same organisation keeps its name
    add("944", 9, "90007", start=3)
    # 905 multi-sport: 6 numbers
    for i, s in enumerate(["90001", "90006", "90009", "districtonly", "90004", "nonsettlement"], start=1):
        add("905", i, s, start=3 if i >= 4 else 0)

    by = {c.regno: c for c in clubs}
    by["905-001"].eik = by["901-001"].eik  # one legal entity with two concurrent registrations (AC-04)
    by["901-030"].end = 3  # deleted, with a matching deletion record
    by["902-012"].end = 4  # deleted; its deletion date equals the registration date
    by["901-002"].changes[4] = {"name": "СК Синтетичен Преименуван 901-002"}
    by["901-003"].changes[4] = {"settlement": "90006"}  # moves from TSA01 to TSB01
    by["902-001"].changes[5] = {"benefit": "частна"}
    by["903-001"].eik_by_version = {0: bad_eik9(501), 1: bad_eik9(501), 2: bad_eik9(501)}  # valid later
    by["903-002"].eik = bad_eik9(502)  # never valid -> no legal entity is invented
    by["903-004"].eik = "9000000004"  # ten digits can never be an EIK
    by["903-003"].benefit = "ТЗ"
    by["902-002"].benefit = "частна"
    return clubs


def _fmt_date(iso: str, gen: str) -> str:
    y, m, d = iso.split("-")
    if gen == "A1":
        return f"{d}.{m}.{y}"
    if gen == "A2":
        return f"{d}-{m}-{y[2:]}"
    return f"{y}/{m}/{d}"


def _location(key: str) -> tuple[str, str, str]:
    if key == "nonsettlement":
        return "кв. Синтетичен", "Бетаград", "Бета тестова"
    if key == "districtonly":
        return "с. Несъществуващо", "Несъществуваща", "Гама тестова"
    t, name, mun = SETTLEMENT[key]
    if key == "90004":  # municipality left empty: unique in the stated district
        return f"{t} {name}", "", DISTRICT_NAME[MUN_DISTRICT[mun]]
    return f"{t} {name}", MUN_NAME[mun], DISTRICT_NAME[MUN_DISTRICT[mun]]


def _truth_geo(key: str) -> dict:
    if key == "nonsettlement":
        return {"settlement": None, "municipality": "TSB01", "district": "TSB", "geo_level": "municipality"}
    if key == "districtonly":
        return {"settlement": None, "municipality": None, "district": "TSC", "geo_level": "district"}
    mun = SETTLEMENT[key][2]
    return {"settlement": key, "municipality": mun, "district": MUN_DISTRICT[mun], "geo_level": "settlement"}


def sport_label(prefix: str, k: int) -> str:
    if prefix == "902" and k >= TENNIS_NEW_FROM:
        return TENNIS_NEW_LABEL
    return FEDERATIONS[prefix][1]


def to_csv_bytes(header: list[str], rows: list[list[str]], double_bom: bool = False) -> bytes:
    """``double_bom`` reproduces the old exports: a second BOM inside the first (quoted) header cell."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow([("\ufeff" + header[0]) if double_bom else header[0], *header[1:]])
    writer.writerows(rows)
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


class World:
    """The synthetic registry: raw files per version and the canonical truth."""

    def __init__(self) -> None:
        self.clubs = build_clubs()

    # ---------- main register ----------
    def active_rows(self, k: int) -> tuple[list[str], list[list[str]]]:
        gen = ACTIVE_VERSIONS[k][2]
        header = A1_COLUMNS if gen == "A1" else A_COLUMNS
        rows = []
        for i, club in enumerate(self.clubs, start=1):
            st = club.state(k)
            if st is None:
                continue
            seat, mun, dist = _location(st["settlement"])
            fed, _sport = FEDERATIONS[club.prefix]
            # Contact-like fields carry planted synthetic markers: they must never leave the raw files.
            contact = {
                "Адрес": f"ул. Синтетична {i}",
                "Телефон, GSM за контакти": "0888" + f"{100000 + i:06d}",
                "e-mail": f"club{i}" + "@" + "example.invalid",
                "Представителство": f"Синтетичен Представител {i:03d}",
            }
            record = {
                "Регистрационен № на СК": club.regno,
                "Дата на регистриране": _fmt_date(club.reg_date, gen),
                "Наименование на СК": st["name"],
                "Седалище": seat,
                "Община": mun,
                "наименование на област": dist,
                "Частна/обществена полза": st["benefit"],
                "ЕИК": st["eik"],
                "Приет за член в СФ": "01.01.2019",
                "Наименование": fed,
                "Член на ОСК №": "",
                "Спорт/сходни спортове": sport_label(club.prefix, k),
                "Удостоверение №": f"{i}/{_fmt_date(club.reg_date, 'A1')}",
                **contact,
            }
            rows.append([record[c] for c in header])
        if k == 1:  # one row with a malformed number: kept, counted as not fully identified (BR-01)
            record = {c: "" for c in header}
            record.update(
                {
                    "Регистрационен № на СК": "90X-1",
                    "Дата на регистриране": _fmt_date("2020-05-05", gen),
                    "Наименование на СК": "СК Синтетичен без номер",
                    "Седалище": "гр. Алфаград",
                    "Община": "Алфаград",
                    "наименование на област": "Алфа тестова",
                    "Частна/обществена полза": "обществена",
                    "ЕИК": eik9(700),
                    "Наименование": FEDERATIONS["901"][0],
                    "Спорт/сходни спортове": "футбол",
                }
            )
            rows.append([record[c] for c in header])
        return header, rows

    def active_csv(self, k: int) -> bytes:
        header, rows = self.active_rows(k)
        return to_csv_bytes(header, rows, double_bom=ACTIVE_VERSIONS[k][2] == "A1")

    def truth(self, k: int) -> list[dict]:
        """Canonical rows of version ``k`` (independent of the pipeline)."""
        out = []
        for club in self.clubs:
            st = club.state(k)
            if st is None:
                continue
            eik = st["eik"]
            entity = eik if len(eik) == 9 and eik == eik9_valid(eik) else None
            if entity is None and club.regno == "903-001":
                entity = club.eik  # exactly one valid EIK is observed for the number in other versions
            out.append(
                {
                    "regno": club.regno,
                    "federation": club.prefix,
                    "sport": "s904" if club.prefix in ("904", "944") else "s" + club.prefix,
                    "entity": entity,
                    "benefit": st["benefit"],
                    "name": st["name"],
                    "registration_date": club.reg_date,
                    **_truth_geo(st["settlement"]),
                }
            )
        if k == 1:
            out.append(
                {
                    "regno": None,
                    "federation": "000",
                    "sport": "s000",
                    "entity": eik9(700),
                    "benefit": "обществена",
                    "name": "СК Синтетичен без номер",
                    "registration_date": "2020-05-05",
                    **_truth_geo("90001"),
                }
            )
        return out

    # ---------- deleted lists (cumulative) ----------
    def deletion_records(self, j: int) -> list[dict]:
        by = {c.regno: c for c in self.clubs}
        recs = []
        chess = [c for c in self.clubs if c.prefix == "904"]
        for i, c in enumerate(chess[:8]):  # fill-down pattern: consecutive days -> unreliable dates
            recs.append(
                {
                    "regno": c.regno,
                    "date": f"2024-05-{1 + i:02d}",
                    "club": c,
                    "quality": "sequential_autofill_suspect",
                    "reason": "На основание чл. 16 от ЗФВС",
                }
            )
        recs.append(
            {
                "regno": chess[8].regno,
                "date": "2023-03-14",
                "club": chess[8],
                "quality": "ok",
                "reason": "Прекратено членство във федерацията",
            }
        )
        recs.append(
            {
                "regno": chess[9].regno,
                "date": "2023-09-02",
                "club": chess[9],
                "quality": "ok",
                "reason": "Изключен от федерацията",
            }
        )
        recs.append(
            {
                "regno": "904-000",
                "date": "2023-11-20",
                "name": "СК Синтетичен Непознат",
                "seat": "гр. Гамаград",
                "sport": "шахмат",
                "quality": "ok",
                "reason": "Заповед № РД-00-000 от примерна дата",
            }
        )
        recs.append(
            {
                "regno": "901-000",
                "date": "2024-02-01",
                "name": "СК Синтетичен Друг Непознат",
                "seat": "гр. Бетаград",
                "sport": "футбол",
                "quality": "ok",
                "reason": "",
            }
        )
        recs.append(
            {
                "regno": "901-030",
                "date": "2025-02-15",
                "club": by["901-030"],
                "quality": "ok",
                "reason": "Прекратено членство във федерацията",
            }
        )
        if j >= 1:
            c = by["902-012"]
            recs.append(
                {
                    "regno": c.regno,
                    "date": c.reg_date,
                    "club": c,
                    "quality": "equals_registration_date",
                    "reason": "Прекратено членство във федерацията",
                }
            )
            recs.append(
                {
                    "regno": "901-099",
                    "date": "2025-04-04",
                    "name": "СК Синтетичен Ненаблюдаван",
                    "seat": "гр. Алфаград",
                    "sport": "футбол",
                    "quality": "ok",
                    "reason": "Определение № 000 по примерно дело",
                }
            )
        if j >= 2:
            recs.append(
                {
                    "regno": "903-099",
                    "date": "2025-08-08",
                    "name": "СК Синтетичен Ненаблюдаван Втори",
                    "seat": "гр. Алфаград",
                    "sport": "плуване, водна топка",
                    "quality": "ok",
                    "reason": "Прекратено членство във федерацията",
                }
            )
        return recs

    def deleted_csv(self, j: int) -> bytes:
        rows = []
        for n, r in enumerate(self.deletion_records(j), start=1):
            club = r.get("club")
            if club is not None:
                st = club.state(club.end if club.end is not None else 0) or {}
                seat = _location(st["settlement"])[0]
                name, sport = st["name"], FEDERATIONS[club.prefix][1]
            else:
                seat, name, sport = r["seat"], r["name"], r["sport"]
            y, m, d = r["date"].split("-")
            rows.append([r["regno"], f"{y}/{m}/{d}", r["reason"], name, seat, sport, f"Синтетичен Представител З{n:03d}"])
        return to_csv_bytes(D_COLUMNS, rows)


def eik9_valid(value: str) -> str | None:
    """Return the value when its check digit is valid (mirror of the public BULSTAT algorithm)."""
    if len(value) != 9 or not value.isdigit():
        return None
    digits = [int(c) for c in value]
    r = sum(d * w for d, w in zip(digits[:8], range(1, 9))) % 11
    if r == 10:
        r = sum(d * w for d, w in zip(digits[:8], range(3, 11))) % 11
        if r == 10:
            r = 0
    return value if r == digits[8] else None


# --------------------------------------------------------------------------------------------------
# Portal emulation
# --------------------------------------------------------------------------------------------------
WRONG_TYPE_ID = "900050"


def _day(label: str) -> str:
    parts = label.split("-")
    return f"{parts[2]}.{parts[1]}.{parts[0]}" if len(parts) == 3 else f"{parts[1]}.{parts[0]}"


class FixtureTransport:
    """Implements the transport protocol of ``sportatlas.sync`` on synthetic data.

    ``scenario`` is a set of flags (also read from ``FIXTURE_SCENARIO``, comma separated):
    new_snapshot, html_resource, truncated_resource, schema_change_resource, wrong_type_resource,
    changed_hash, duplicate_content, vanished, source_down, incomplete_listing, row_drop_resource,
    fail_download:<id>, interrupt_after:<n>, unreviewed.
    """

    def __init__(self, scenario: set[str] | None = None):
        self.scenario = set(scenario or ())
        self.world = World()
        self.downloads = 0
        self.list_calls = 0
        self.request_count = 0

    # ----- catalogue of resources -----
    def _resources(self) -> list[dict]:
        out: list[dict] = []

        def res(rid: int, name: str, body, created: str, version: str = "1", updated: str | None = None) -> None:
            out.append(
                {
                    "id": rid,
                    "uri": f"fixture-{rid}",
                    "name": name,
                    "created_at": created,
                    "updated_at": updated or created,
                    "version": version,
                    "file_format": "CSV",
                    "_body": body,
                }
            )

        n_active = BASE_ACTIVE + (1 if "new_snapshot" in self.scenario else 0)
        n_deleted = BASE_DELETED + (1 if "new_snapshot" in self.scenario else 0)
        for k in range(n_active):
            label, precision, _gen = ACTIVE_VERSIONS[k]
            title = "Регистър на спортните клубове - " + ("към " if precision == "day" else "") + _day(label)
            created = "2021-11-26 19:10:00" if k < 2 else f"{label[:7]}-28 10:00:00"
            body = lambda k=k: self.world.active_csv(k)
            version, updated = "1", None
            if k == 4 and "changed_hash" in self.scenario:  # silent correction of an existing resource
                body = lambda k=k: self.world.active_csv(k).replace(
                    "СК Синтетичен 901-004".encode(), "СК Синтетичен Поправен 901-004".encode()
                )
                version, updated = "2", "2025-07-01 09:00:00"
            res(900001 + k, title, body, created, version, updated)
        for j in range(n_deleted):
            label, _gen = DELETED_VERSIONS[j]
            res(
                900021 + j,
                f"Заличени спортни клубове - към {_day(label)}",
                (lambda j=j: self.world.deleted_csv(j)),
                f"{label[:7]}-28 11:00:00",
            )
        # a resource titled as a deleted list that actually holds the main register (known, reviewed case)
        res(
            int(WRONG_TYPE_ID),
            "Заличени спортни клубове - към 23.04.2025",
            (lambda: self.world.active_csv(4)),
            "2025-04-25 12:00:00",
        )
        if "html_resource" in self.scenario:
            res(
                900061,
                "Регистър на спортните клубове - към 01.08.2025",
                (lambda: b"<!DOCTYPE html><html><body>Service temporarily unavailable</body></html>"),
                "2025-08-02 10:00:00",
            )
        if "truncated_resource" in self.scenario:
            res(
                900062,
                "Регистър на спортните клубове - към 02.08.2025",
                (lambda: self.world.active_csv(5)[: len(self.world.active_csv(5)) // 2] + b'"'),
                "2025-08-03 10:00:00",
            )
        if "schema_change_resource" in self.scenario:

            def changed() -> bytes:
                header, rows = self.world.active_rows(5)
                drop = header.index("ЕИК")
                return to_csv_bytes(
                    [h for i, h in enumerate(header) if i != drop], [[v for i, v in enumerate(r) if i != drop] for r in rows]
                )

            res(900063, "Регистър на спортните клубове - към 03.08.2025", changed, "2025-08-04 10:00:00")
        if "wrong_type_resource" in self.scenario:
            res(
                900064,
                "Регистър на спортните клубове - към 04.08.2025",
                (lambda: self.world.deleted_csv(1)),
                "2025-08-05 10:00:00",
            )
        if "row_drop_resource" in self.scenario:

            def dropped() -> bytes:
                header, rows = self.world.active_rows(5)
                return to_csv_bytes(header, rows[:10])

            res(900065, "Регистър на спортните клубове - към 05.08.2025", dropped, "2025-08-06 10:00:00")
        if "duplicate_content" in self.scenario:
            res(
                900066,
                "Регистър на спортните клубове - към 06.08.2025",
                (lambda: self.world.active_csv(5)),
                "2025-08-07 10:00:00",
            )
        if "vanished" in self.scenario:
            out[:] = [r for r in out if r["id"] != 900002]
        return sorted(out, key=lambda r: -r["id"])

    def reviewed_exclusions(self) -> dict[str, dict]:
        if "unreviewed" in self.scenario:
            return {}
        from sportatlas.common import sha256_bytes

        return {
            WRONG_TYPE_ID: {
                "resource_id": WRONG_TYPE_ID,
                "sha256": sha256_bytes(self.world.active_csv(4)),
                "reason_code": "content_matches_other_type",
                "decided_on": "2025-05-01",
                "note": "Synthetic reviewed exclusion.",
            }
        }

    # ----- portal API surface used by the ETL -----
    def _check_up(self) -> None:
        from sportatlas.sync import TransportError

        self.request_count += 1
        if "source_down" in self.scenario:
            raise TransportError("fixture: source unavailable")

    def dataset_details(self) -> dict:
        self._check_up()
        return {
            "name": "Синтетичен набор (fixture)",
            "uri": "fixture-dataset",
            "terms_of_use_id": 1,
            "version": "1",
            "org": {"name": "Синтетичен издател"},
        }

    def terms_of_use(self, _terms_id: int) -> dict:
        self._check_up()
        return {"name": "Синтетични данни (fixture) – не са данни от регистъра"}

    def list_resources(self) -> tuple[list[dict], int | None]:
        self._check_up()
        self.list_calls += 1
        resources = [{k: v for k, v in r.items() if k != "_body"} for r in self._resources()]
        total = len(resources)
        if "incomplete_listing" in self.scenario:
            return resources[:-2], total
        return resources, total

    def download(self, resource: dict):
        from sportatlas.sync import DownloadResult, TransportError

        self.request_count += 1
        rid = str(resource["id"])
        for flag in self.scenario:
            if flag.startswith("interrupt_after:") and self.downloads >= int(flag.split(":")[1]):
                raise KeyboardInterrupt
        if f"fail_download:{rid}" in self.scenario or "source_down" in self.scenario:
            raise TransportError("fixture: download failed")
        self.downloads += 1
        body = next(r["_body"] for r in self._resources() if str(r["id"]) == rid)()
        html = body.lstrip().lower().startswith(b"<!doctype")
        return DownloadResult(
            status=200,
            content_type="text/html; charset=UTF-8" if html else "text/csv;charset=UTF-8",
            body=body,
            headers={},
            url=f"fixture://resource/{rid}",
        )


# --------------------------------------------------------------------------------------------------
# Reference geography (synthetic EKATTE archive and boundary archives)
# --------------------------------------------------------------------------------------------------
def ekatte_zip_bytes(year: int) -> bytes:
    footer = {"Дата и час на изготвяне на справката": "01/01/2026 03:00", "Данните са актуални към": "31/12/2025"}
    atte = []
    for ekatte, t, name, mun in SETTLEMENTS:
        if year == 2022 and ekatte in OLD_NAME:
            name = OLD_NAME[ekatte]
        atte.append({"ekatte": ekatte, "t_v_m": t, "name": name, "oblast": MUN_DISTRICT[mun], "obshtina": mun})
    obst = [{"obshtina": c, "name": n} for c, n, _ in MUNICIPALITIES]
    obl = [{"oblast": c, "name": n} for c, n in DISTRICTS]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in (("ek_atte.json", atte), ("ek_obst.json", obst), ("ek_obl.json", obl)):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 3, 0, 0))
            zf.writestr(info, json.dumps(data + [footer], ensure_ascii=False))
    return buf.getvalue()


def _write_boundaries(nsi_raw: Path, cfg: dict) -> None:
    """Rectangles in the source projection of the real files; clearly not a real map."""
    import geopandas as gpd
    import py7zr
    from shapely.geometry import box
    from shapely.ops import unary_union

    bref = cfg["nsi"]["reference_pins"]["boundaries_reference"]
    x0, y0, size = 300_000.0, 4_720_000.0, 20_000.0
    squares = {code: box(x0 + i * size, y0, x0 + (i + 1) * size, y0 + size) for i, (code, _n, _d) in enumerate(MUNICIPALITIES)}
    lau = gpd.GeoDataFrame(
        {
            "Identifier": [c for c, _, _ in MUNICIPALITIES],
            "Name": [n for _, n, _ in MUNICIPALITIES],
            "UnitLevel": "LAU",
            "DistrictCode": [d for _, _, d in MUNICIPALITIES],
            "VersionId": "fixture",
        },
        geometry=[squares[c] for c, _, _ in MUNICIPALITIES],
        crs=bref["source_crs"],
    )
    d_geoms = [unary_union([squares[c] for c, _, d in MUNICIPALITIES if d == code]) for code, _ in DISTRICTS]
    nuts = gpd.GeoDataFrame(
        {
            "Identifier": [c for c, _ in DISTRICTS] + ["TS0"],
            "Name": [n for _, n in DISTRICTS] + ["Тестов регион"],
            "UnitLevel": ["NUTS3"] * len(DISTRICTS) + ["NUTS1"],
            "VersionId": "fixture",
        },
        geometry=d_geoms + [unary_union(d_geoms)],
        crs=bref["source_crs"],
    )
    tmp = nsi_raw / "_fixture_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    for key, gdf, spec in (("spatial_lau_2024", lau, bref["lau"]), ("spatial_nuts_2024", nuts, bref["nuts"])):
        gpkg = tmp / spec["file"]
        gpkg.unlink(missing_ok=True)
        gdf.to_file(gpkg, layer=spec["layer"], driver="GPKG")
        target = nsi_raw / f"{key}.7z"
        with py7zr.SevenZipFile(target, "w") as zf:
            zf.write(gpkg, spec["file"])
        gpkg.unlink()
    tmp.rmdir()


def ensure_fixture_reference(nsi_raw: Path, cfg: dict) -> int:
    """Write the synthetic reference files that are not in the cache yet; returns how many were created."""
    nsi_raw.mkdir(parents=True, exist_ok=True)
    created = 0
    for year in cfg["nsi"]["ekatte_archive_years"]:
        path = nsi_raw / f"ekatte_archive_{year}.zip"
        if not path.exists():
            path.write_bytes(ekatte_zip_bytes(year))
            created += 1
    if not (nsi_raw / "spatial_lau_2024.7z").exists() or not (nsi_raw / "spatial_nuts_2024.7z").exists():
        _write_boundaries(nsi_raw, cfg)
        created += 2
    return created
