"""Synthetic registry, EKATTE and boundaries for tests and the fixture stack.

Everything here is invented: place names, codes, clubs, identifiers, contacts. Codes start with "Q" so they can
never be mistaken for official NSI codes. The structure mirrors the real files (header variants, date layouts,
double BOM, deletion lists, a gap of more than six months between versions).
"""
from __future__ import annotations

import csv
import io
import json
import random
import zipfile
from dataclasses import dataclass, field

DISTRICT_NAMES = ["Алфа", "Бета", "Гама", "Делта", "Епсилон", "Зета", "Ета", "Тета", "Йота", "Капа", "Ламбда", "Мю",
                  "Ню", "Кси", "Омикрон", "Пи", "Ро", "Сигма", "Тау", "Ипсилон", "Фи", "Хи", "Пси", "Омега", "Север",
                  "Юг", "Изток", "Запад"]
SPORTS = [  # (prefix, sport label, federation label)
    ("101", "футбол", "Тестов футболен съюз"),
    ("102", "баскетбол", "Българска федерация по тестов баскетбол"),
    ("103", "волейбол", "Българска федерация по тестов волейбол"),
    ("104", "лека атлетика", "Българска федерация по тестова атлетика"),
    ("105", "тенис", "Българска федерация по тестов тенис"),
    ("106", "борба", "Българска федерация по тестова борба"),
    ("107", "плувни спортове", "Българска федерация тестови плувни спортове"),
    ("108", "шахмат", "Българска федерация по тестов шахмат"),
    ("109", "карате", "Българска национална федерация по тестово карате"),
    ("110", "бокс", "Българска федерация по тестов бокс"),
    ("111", "джудо", "Българска федерация по тестово джудо"),
    ("112", "художествена гимнастика", "Българска федерация по тестова гимнастика"),
    ("113", "кик-бокс и муай-тай", "Българска конфедерация по тестов кик-бокс"),
    ("114", "конен спорт", "Българска федерация по тестов конен спорт"),
    ("115", "тенис на маса", "Българска федерация по тестов тенис на маса"),
    ("116", "хандбал", "Българска федерация по тестов хандбал"),
    ("117", "фехтовка", "Българска федерация по тестова фехтовка"),
    ("118", "гребане", "Българска федерация по тестово гребане"),
]
RENAMED = {"тенис": "тенис, падел, пикълбол"}  # from 2026-02-10 on (label canonicalisation test)
MAIN_LABELS = ["2019-07", "2019-10", "2020-03", "2020-12", "2021-01", "2021-06", "2022-04", "2025-01", "2025-08-21",
               "2026-02-10", "2026-09-25"]
DELETION_LABELS = ["2025-08-21", "2026-09-25"]

HEADER_NEW = ["Регистрационен № на СК", "Дата на регистриране", "Наименование на СК", "Седалище", "Община",
              "наименование на област", "Адрес", "Частна/обществена полза", "ЕИК", "Приет за член в СФ",
              "Телефон, GSM за контакти", "e-mail", "Наименование", "Член на ОСК №", "Представителство",
              "Спорт/сходни спортове", "Удостоверение №"]
HEADER_OLD = [h for h in HEADER_NEW if h != "Телефон, GSM за контакти"]
HEADER_DEL = ["Регистрационен № на СК", "Дата заличаване", "Мотиви заличаване", "Наименование на СК", "Седалище",
              "Спорт/сходни спортове", "Представителство"]
REASONS = ["Прекратено членство във федерацията", "Заповед № РД-01-{n} на министъра", "Изключен от федерацията"]
# values that must never reach the database (privacy tests look for them)
FAKE_PHONE = "0887 000 {n:03d}"
FAKE_EMAIL = "club{n}@example.invalid"
FAKE_PERSON = "Синтетично Лице {n}"
FAKE_ADDRESS = "ул. Измислена {n}"


def district_codes() -> list[str]:
    return ["Q" + chr(65 + i // 26) + chr(65 + i % 26) for i in range(28)]


def municipalities() -> list[tuple[str, str, str]]:
    """(code, name, district_code) — 265 municipalities in 28 districts."""
    out = []
    for i, d in enumerate(district_codes()):
        n = 10 if i < 13 else 9
        for k in range(1, n + 1):
            name = DISTRICT_NAMES[i] if k == 1 else f"{DISTRICT_NAMES[i]} {k}"
            out.append((f"{d}{k:02d}", name, d))
    return out


def ekatte_zip_bytes(as_of: str = "23/12/2025", rename_first: bool = False) -> bytes:
    footer = {"Дата и час на изготвяне на справката": "01/01/2026 03:00", "Данните са актуални към": as_of}
    munis = municipalities()
    atte, obst = [], []
    for k, (code, name, d) in enumerate(munis):
        ek = f"9{k:04d}"
        town = ("Старо " + name) if (rename_first and k == 0) else name
        atte.append({"ekatte": ek, "t_v_m": "гр.", "name": town, "oblast": d, "obshtina": code})
        atte.append({"ekatte": f"8{k:04d}", "t_v_m": "с.", "name": f"Поле {name}", "oblast": d, "obshtina": code})
        obst.append({"obshtina": code, "ekatte": ek, "name": name})
    obl = [{"oblast": d, "ekatte": f"9{i:04d}", "name": DISTRICT_NAMES[i]} for i, d in enumerate(district_codes())]
    # pad the classifier so the archive passes the size checks of sportatlas.reference
    for j in range(5000):
        code, name, d = munis[j % len(munis)]
        atte.append({"ekatte": f"7{j:04d}", "t_v_m": "с.", "name": f"Махала {j}", "oblast": d, "obshtina": code})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ek_atte.json", json.dumps(atte + [footer], ensure_ascii=False))
        z.writestr("ek_obst.json", json.dumps(obst + [footer], ensure_ascii=False))
        z.writestr("ek_obl.json", json.dumps(obl + [footer], ensure_ascii=False))
    return buf.getvalue()


def municipality_polygons():
    """GeoDataFrame (EPSG:9391) of 265 rectangles inside Bulgaria's bounding box."""
    import geopandas as gpd
    from shapely.geometry import box

    rows = []
    munis = municipalities()
    by_d: dict[str, list[str]] = {}
    for code, _, d in munis:
        by_d.setdefault(d, []).append(code)
    lon0, lat0, w, h = 22.6, 41.5, 5.8 / 7, 2.6 / 4
    for i, d in enumerate(district_codes()):
        cx, cy = lon0 + (i % 7) * w, lat0 + (i // 7) * h
        codes = by_d[d]
        sw = w / len(codes)
        for k, code in enumerate(codes):
            rows.append({"code": code, "geometry": box(cx + k * sw, cy, cx + (k + 1) * sw, cy + h)})
    return gpd.GeoDataFrame(rows, crs=4326).to_crs(9391)


def _eik_valid(digits8: str) -> str:
    d = [int(c) for c in digits8]
    r = sum(x * w for x, w in zip(d, range(1, 9))) % 11
    if r == 10:
        r = sum(x * w for x, w in zip(d, range(3, 11))) % 11
        if r == 10:
            r = 0
    return digits8 + str(r)


@dataclass
class Club:
    regno: str
    name: str
    sport: int
    muni: int
    eik: str
    regdate: str
    n: int


@dataclass
class Resource:
    id: str
    title: str
    body: bytes
    updated_at: str = "2026-01-01 00:00:00"
    version: str = "1"
    uri: str = field(default="")

    def as_listing(self) -> dict:
        return {"id": int(self.id), "uri": self.uri or f"uri-{self.id}", "name": self.title, "updated_at": self.updated_at,
                "version": self.version, "file_format": "CSV"}


def _date(label: str) -> tuple[int, int, int]:
    y, m = int(label[:4]), int(label[5:7])
    d = int(label[8:10]) if len(label) > 7 else 28
    return y, m, d


def _fmt_date(y: int, m: int, d: int, layout: str) -> str:
    if layout == "old":
        return f"{d:02d}.{m:02d}.{y}"
    if layout == "2025-01":
        return f"{d:02d}-{m:02d}-{y % 100:02d}"
    return f"{y}/{m:02d}/{d:02d}"


def _csv(header: list[str], rows: list[list[str]], double_bom: bool) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    hdr = list(header)
    if double_bom:
        hdr[0] = "﻿" + hdr[0]
    w.writerow(hdr)
    w.writerows(rows)
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


def generate(seed: int = 7):
    """Return (main_resources, deletion_resources, expectations) as synthetic payloads."""
    rng = random.Random(seed)
    munis = municipalities()
    # clubs concentrate in some municipalities; QAA01 is the biggest
    hot = [0, 1, 2, 10, 11, 20, 30, 40, 50, 60, 70, 80, 90, 100, 120, 140, 160, 180, 200, 220, 240, 260]
    weights = [30, 6, 4, 8, 3, 5, 5, 4, 4, 3, 3, 3, 3, 2, 2, 2, 2, 2, 2, 2, 2, 1]
    seq = {p: 0 for p, _, _ in SPORTS}
    alive: list[Club] = []
    gone: list[tuple[Club, str]] = []
    counter = 0

    def new_club(label: str) -> Club:
        nonlocal counter
        counter += 1
        s = rng.choices(range(len(SPORTS)), weights=[30, 8, 8, 6, 5, 5, 4, 4, 4, 3, 3, 3, 2, 2, 2, 2, 2, 2])[0]
        p = SPORTS[s][0]
        seq[p] += 1
        m = rng.choices(hot, weights=weights)[0]
        y, mo, _ = _date(label)
        if counter % 23 == 0 and alive:
            eik = alive[-1].eik  # one legal entity with two registrations
        elif counter % 37 == 0:
            eik = _eik_valid("0" + f"{rng.randrange(10**7):07d}")[1:]  # 8 digits, valid when zero-padded
        else:
            eik = _eik_valid(f"{rng.randrange(1, 9)}{rng.randrange(10**7):07d}")
        return Club(f"{p}-{seq[p]:03d}", f"СК „Синтетичен {counter}“", s, m, eik, f"{y}-{mo:02d}-{rng.randrange(1, 28):02d}",
                    counter)

    mains, versions_rows = [], {}
    sizes = {"2019-07": 12, "2019-10": 25, "2020-03": 60, "2020-12": 110, "2021-01": 112, "2021-06": 118, "2022-04": 124,
             "2025-01": 150, "2025-08-21": 158, "2026-02-10": 163, "2026-09-25": 170}
    for vi, label in enumerate(MAIN_LABELS):
        # removals (not in the first versions)
        if vi >= 4:
            for _ in range(2 + vi % 3):
                c = alive.pop(rng.randrange(len(alive)))
                gone.append((c, label))
        while len(alive) < sizes[label]:
            alive.append(new_club(label))
        layout = "old" if label <= "2022-04" else ("2025-01" if label == "2025-01" else "new")
        header = HEADER_OLD if layout == "old" else HEADER_NEW
        rows = []
        for c in alive:
            prefix, sport, fed = SPORTS[c.sport]
            if label >= "2026-02-10":
                sport = RENAMED.get(sport, sport)
            code, mname, d = munis[c.muni]
            dname = DISTRICT_NAMES[district_codes().index(d)]
            y, mo, dd = (int(x) for x in c.regdate.split("-"))
            rec = {
                "Регистрационен № на СК": c.regno, "Дата на регистриране": _fmt_date(y, mo, dd, layout),
                "Наименование на СК": c.name, "Седалище": f"гр. {mname}", "Община": mname,
                "наименование на област": dname, "Адрес": FAKE_ADDRESS.format(n=c.n),
                "Частна/обществена полза": "обществена", "ЕИК": c.eik, "Приет за член в СФ": "да",
                "Телефон, GSM за контакти": FAKE_PHONE.format(n=c.n % 1000), "e-mail": FAKE_EMAIL.format(n=c.n),
                "Наименование": fed, "Член на ОСК №": "", "Представителство": FAKE_PERSON.format(n=c.n),
                "Спорт/сходни спортове": sport, "Удостоверение №": f"{c.n}/2020",
            }
            rows.append([rec[h] for h in header])
        if label == "2022-04":  # a malformed registration number: kept as a club, not in flows
            rows.append(["12-34", _fmt_date(2021, 5, 5, "old"), "СК „Без номер“", f"гр. {munis[0][1]}", munis[0][1],
                         DISTRICT_NAMES[0], "", "обществена", "", "", "", SPORTS[0][2], "", "", SPORTS[0][1], ""])
        prec_title = f"{label[5:7]}.{label[:4]}" if len(label) == 7 else f"{label[8:10]}.{label[5:7]}.{label[:4]}"
        mains.append(Resource(str(1000 + vi * 2), f"Регистър на спортните клубове - към {prec_title}",
                              _csv(header, rows, double_bom=layout == "old"), updated_at=f"{label[:7]}-28 10:00:00"))
        versions_rows[label] = {c.regno for c in alive}
    deletions = []
    for k, label in enumerate(DELETION_LABELS):
        rows = []
        for j, (c, when) in enumerate(gone):
            if when > label:
                continue
            prefix, sport, _ = SPORTS[c.sport]
            y, mo, _ = _date(when)
            reason = REASONS[j % 3].format(n=100 + j)
            rows.append([c.regno, f"{y}/{mo:02d}/{(j % 20) + 1:02d}", reason, c.name, f"гр. {munis[c.muni][1]}", sport,
                         FAKE_PERSON.format(n=c.n)])
        if k == len(DELETION_LABELS) - 1:
            # sport attribution by number (FIX_SPEC_1 B2): a known number listed under a wrong label (rule 1),
            # a placeholder number of a known prefix (rule 2) and an unknown prefix (rule 3)
            if rows:
                rows[0][5] = "грешен етикет"
            rows.append(["101-000", "2026/03/03", "Заповед № РД-01-999 на министъра", "СК „Стар футбол“", f"гр. {munis[0][1]}",
                         "футбол (стар етикет)", FAKE_PERSON.format(n=9001)])
            rows.append(["999-001", "2026/03/04", "Изключен от федерацията", "СК „Непознат“", f"гр. {munis[0][1]}",
                         "непознат спорт", FAKE_PERSON.format(n=9002)])
        title = f"Заличени спортни клубове - към {label[8:10]}.{label[5:7]}.{label[:4]}"
        deletions.append(Resource(str(1001 + 2 * MAIN_LABELS.index(label)), title, _csv(HEADER_DEL, rows, False),
                                  updated_at=f"{label} 10:00:00"))
    expect = {"latest_clubs": len(alive), "gone": len(gone) + 2, "regsets": versions_rows,
              "first_gone": gone[0][0].regno, "first_gone_sport": RENAMED.get(SPORTS[gone[0][0].sport][1], SPORTS[gone[0][0].sport][1])}
    return mains, deletions, expect


class MockTransport:
    """In-memory portal (sync.Transport protocol + dataset details/terms)."""

    TERMS = "Условия за предоставяне на информация без защитени авторски права (CC0)."

    def __init__(self, resources: list[Resource], fail_after: int | None = None):
        self.resources = {r.id: r for r in resources}
        self.downloads: list[str] = []
        self.requests = 0
        self.fail_after = fail_after

    def dataset_details(self):
        self.requests += 1
        return {"terms_of_use_id": 1}

    def terms_of_use(self, _id):
        self.requests += 1
        return {"name": self.TERMS}

    def list_resources(self):
        self.requests += 1
        items = [r.as_listing() for r in sorted(self.resources.values(), key=lambda r: -int(r.id))]
        return items, len(items)

    def download(self, resource: dict):
        from sportatlas.sync import DownloadResult, TransportError

        if self.fail_after is not None and len(self.downloads) >= self.fail_after:
            raise TransportError("simulated interruption")
        self.requests += 1
        rid = str(resource["id"])
        self.downloads.append(rid)
        body = self.resources[rid].body
        return DownloadResult(status=200, content_type="text/csv;charset=UTF-8", body=body, headers={}, url=f"mock://{rid}")
