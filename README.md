# SportAtlas BG

Уеб платформа върху всички публикувани версии на **Регистъра на спортните клубове** на Министерството на младежта и спорта (data.egov.bg, 07.2019 – днес). Показва къде е регистриран организираният спорт и как се променя между версиите на регистъра. Курсов проект по СПАСИ, вариант 1 — повторно използване на отворени данни.

## За потребителите

**Стартиране (локално):**

```bash
docker compose up --build
```

След това отворете http://localhost:8080. При първото стартиране платформата изтегля всички версии на регистъра от официалния API на data.egov.bg и справочните данни на НСИ (около 70 заявки, по една в секунда) — екранът „Подготвяме данните“ показва напредъка. Данните се пазят в `./data` и следващите стартирания са мигновени. Всеки ден в 03:00 се проверява за нова версия; изтегля се само при промяна.

**Екрани:**

- **Карта** — броят клубове, спортове, федерации и общини с клуб; карта по общини или области (клубове, спортове или изменение), филтър по спорт, панел за избраната община/област и таблица с търсене.
- **Профил на община / област** — показатели в сравнение с областта и България, сравнение с до две други общини (области), клубове във времето, клубове и изменение по спорт, списък на клубовете.
- **Спортове** — класация на спортовете и федерациите, най-големите изменения, разпределение на спортовете по области.
- **Профил на спорт** — карта и списък на общините/областите, клубове във времето, списък на клубовете.
- **Динамика** — броят клубове във всяка версия, вписани и отпаднали клубове между версиите, заличени клубове по година (по спорт или основание).

Всяка графика във времето (броят клубове по версии, вписани/отпаднали, заличени клубове по година, „Клубове във времето“ в профилите) може да се покаже и като таблица с превключвателя „Графика | Таблица“.

В горния десен ъгъл **„Данни към“** избира версията на регистъра, а **„Сравнение с“** — версията, спрямо която се изчислява всяко изменение. Всяка графика се изтегля като PNG и CSV, всяка таблица като CSV. Адресът на страницата пази избора и може да се споделя.

**Данни и лични данни:** платформата съхранява само наименование, спорт, федерация, седалище и дата на вписване на клубовете (и регистрационния номер — само за свързване на версиите; той не се показва и не се изтегля). Представители, телефони, имейли, адреси и ЕИК не се записват. Източници и цитиране — в `docs/data-sources.md`; кореспонденция с институциите — в `docs/permissions.md`; как работи обновяването — в `docs/sync.md`.

## For developers (English)

### Layout

```
data-analysis/        tested analysis package `sportatlas` (parsing, normalisation, sync, geo, privacy) + the analysis report
app/backend/          package `sportatlas_app`: ETL (etl/), SQLite schema and access (db/), FastAPI (api/), CLI, scheduler
app/frontend/         React 19 + TypeScript + Vite + TanStack Query + ECharts 6
docs/                 decisions.md, data-sources.md, sync.md, permissions.md
Dockerfile            node build -> python 3.13 runtime; one container, one SQLite file in /data
```

### Local development

```bash
python3.13 -m venv app/backend/.venv
app/backend/.venv/bin/pip install -e "data-analysis[geo,dev]" -e "app/backend[dev]"
cd app/frontend && npm ci && cd ../..

# synthetic fixture data (no network): builds data-fixture/ through the real pipeline
app/backend/.venv/bin/python app/backend/scripts/make_fixture_db.py data-fixture
SPORTATLAS_DATA_DIR=$PWD/data-fixture SYNC_ENABLED=false PORT=8090 app/backend/.venv/bin/sportatlas-app serve
cd app/frontend && SPORTATLAS_API=http://127.0.0.1:8090 npm run dev     # http://127.0.0.1:5173
```

Never run the server against an empty data directory unless a full download is intended: without a database it starts the bootstrap (≈ 70 requests to data.egov.bg and nsi.bg).

### Tests

```bash
(cd data-analysis && .venv/bin/python -m pytest)          # 72 analysis tests
(cd app/backend && .venv/bin/python -m pytest)            # ETL, privacy, metrics, API contract (synthetic data)
(cd app/frontend && npm test)                             # Vitest: formatting, scales, versions, CSV, trend helpers
(cd app/frontend && npm run e2e)                          # Playwright against a synthetic fixture stack on :18090
```

Test fixtures are synthetic (`app/backend/tests/fixtures/synthetic.py`): invented places with codes starting with `Q`, invented clubs and contacts.

### Docker

```bash
docker compose up --build                                                  # real data, http://localhost:8080
docker compose -f docker-compose.yml -f docker-compose.fixture.yml up --build   # synthetic data, http://localhost:18080
```

Environment: `SPORTATLAS_DATA_DIR` (default `/data` in Docker), `PORT` (8080), `SYNC_ENABLED` (true), `SYNC_DAILY_AT` (03:00, Europe/Sofia), `LOG_LEVEL` (info).

### CLI

`sportatlas-app serve | bootstrap [--offline] | sync | rebuild --from-stored | rebuild --from-source --i-understand-bulk-download | status | privacy-check` — see `docs/sync.md`.

### Rules

- Never commit registry data, NSI data, databases, exports or screenshots with real data (`/data`, `/data-fixture`, `/data-dev`, `/data-e2e` are git-ignored).
- Network: only the official data.egov.bg API and the NSI URLs in `data-analysis/config/sources.json`, at most 1 request per second.
- UI text in Bulgarian; code, comments, commits and logs in English.
- Implementation decisions and spec/design conflicts: `docs/decisions.md`.

Licence: MIT.
