# SportAtlas BG — отчет за реализацията

Работен документ. Попълва се етап по етап; всеки етап завършва с тестове, проверка за лични данни и един локален commit в `master` (без push).

## 1. План по етапи

| Етап | Съдържание | Изход |
|---|---|---|
| 0 | Прочит на спецификациите, отчетите и кода; 72-та теста на анализа; скелет на хранилището | скелетът е комитнат |
| 1 | Пакетиране на `sportatlas`; `reasons.py`; `category_notes.json`; `reviewed_exclusions.json`; закрепени хешове на справочниците; сурогатни ключове; `geo_build`; `bundle build/verify/publish`; миграции и роли; `verify-baseline`; корекциите в аналитичните отчети | реалната ревизия е публикувана локално; базовата линия минава |
| 2 | Образи, `compose.yaml`, услуги `db`/`migrate`/`bootstrap`; стъпки, състояние и диагностика на bootstrap; fixture източник; `compose.test.yaml` | шестте изисквания към bootstrap са демонстрирани |
| 3 | Домейн заявки, всички маршрути на API, CSV, грешки, кеш, ограничение на честотата, OpenAPI | тестове за семантика и API; обхождане за лични данни; `make bench` |
| 4 | Скелет на интерфейса, тема, `urlState`, Общ преглед, Атлас, История (серии), Сравнения, Методология; услуга `web` | основният E2E път |
| 5 | Профили, промени между версии, регистърни събития, експорт CSV/PNG/SVG, режим на промяна, каталог | AC-05, 06, 07, 09, 11, 12 |
| 6 | `sync` с всички режими, `--dry-run`, scheduler, лента за по-нова ревизия, състояние | AC-10, AC-13 |
| 7 | Достъпност, сигурност, производителност, E2E на три ширини, чиста среда, снимки, документация | критериите за завършеност |

## 2. Дневник на етапите

### Етап 0 — Подготовка

- Прочетени: спецификацията за имплементация, SRS, правният анализ, дефиницията на проекта; отчетите `EXECUTIVE_SUMMARY`, `identity_rules`, `normalization_report`, `historical_methodology`, `ingestion_feasibility`, `privacy_and_provenance`, `limitations_and_questions`; целият код на `data-analysis/sportatlas/` и скриптовете `profile`, `normalize`, `history`, `discover`, `fetch`, `fetch_reference`, `check_public`, `run_all`, `verify_reproducibility`. От `analyze.py` е прочетена частта с категоризацията на основанията и списъкът на изходните таблици.
- Тестове на анализа преди каквато и да е промяна: `cd data-analysis && .venv/bin/python -m pytest` → `72 passed in 0.82s`.
- Изходно състояние на Git: commit `f04e727`, работното дърво чисто (само неигнориран `.DS_Store`).
- Среда: Docker 29.1.3, Compose v5.0.0, Node 22.18.0, npm 10.9.3, Python 3.13.3, Apple M3 Pro (11 ядра, 36 GB).

### Етап 1 — Данни и основа

Направено:

- `data-analysis/pyproject.toml` — пакетът `sportatlas` е инсталируем (версия 0.2.0); `scripts/_bootstrap.py` продължава да работи при директно пускане.
- `sportatlas/reasons.py` (категоризация на основанията, изнесена от `scripts/analyze.py`, който вече я импортира) и `sportatlas/reference.py` (проверка на архивите на ЕКАТТЕ, изнесена от `scripts/fetch_reference.py`).
- Малки, обратно съвместими разширения на пакета: `SPORTATLAS_PROCESSED_DIR`, `SPORTATLAS_CONFIG_DIR`, `SPORTATLAS_PIN_MANIFEST` (точен набор от версии на съдържанието), `SPORTATLAS_SKIP_LOCAL_REFERENCE` (продуктът не чете локалните еталонни файлове); `run_sync(..., reviewed=...)` за прегледани изключения; запис на състоянието след всеки обработен ресурс (продължаване след прекъсване); спазване на `Retry-After` при 429.
- `config/reviewed_exclusions.json` (ресурс 83954 с реалния му SHA-256 от локалната карантина), `config/category_notes.json` (преглед на четирите смени на наименование в рамките на префикс), закрепени SHA-256 на шестте файла на НСИ и хешове на кодовете на 28-те области и 265-те общини в `config/sources.json`.
- Backend пакет `sportatlas_app`: настройки, методологични параметри, Alembic миграция с цялата схема (`core`, `ops`, `catalog`), роля само за четене, ETL модули (`reference`, `geo_build`, `inventory`, `pipeline`, `bundle_build`, `bundle_verify`, `publish`, `catalog`, `baseline`, `privacy_check`, CLI `sportatlas-etl`).
- Синтетичен източник (`etl/fixture_source.py`): измислен „портал“ с трите поколения схема, два списъка на заличените, един грешно качен ресурс, синтетичен ЕКАТТЕ и GeoPackage с 3 области и 7 общини, плюс независим модел на „истината“ за тестовете.

Доказателства (реални изходи, 08.12.2026, локална PostgreSQL 19.0 в контейнер):

```text
$ sportatlas-etl verify-baseline
[baseline] 43 active snapshots, 16 deletion lists, 132036 rows -> r-faf7672ba90e
[baseline] bundle r-faf7672ba90e: 46 structural checks, 0 failed
[baseline] ok   AC-01 active_snapshots: got 43, expected 43
[baseline] ok   AC-01 deletion_lists: got 16, expected 16
[baseline] ok   AC-01 quarantined_or_excluded: got 1, expected 1
[baseline] ok   AC-01 latest registrations: got 4487, expected 4487
[baseline] ok   AC-01 latest entities: got 4481, expected 4481
[baseline] ok   AC-01 latest categories: got 109, expected 109
[baseline] ok   AC-01 latest federations: got 111, expected 111
[baseline] ok   AC-02 municipalities_with: got 241, expected 241
[baseline] ok   AC-02 municipalities_without: got 24, expected 24
[baseline] ok   AC-02 municipalities_one_category: got 54, expected 54
[baseline] ok   AC-02 capital municipality: got 1070, expected 1070
[baseline] ok   AC-03 delta: got 657, expected 657
[baseline] ok   AC-03 delta pct: got 17.15, expected 17.15
[baseline] ok   AC-03 municipalities A: got 245, expected 245
[baseline] ok   AC-06 deletions list_rows: got 5399, expected 5399
[baseline] ok   AC-06 deletions unique: got 739, expected 739
[baseline] ok   AC-06 deletions in_latest_list: got 725, expected 725
[baseline] ok   AC-06 deletions reliable_date: got 675, expected 675
[baseline] ok   regression transitions vs snapshot_transitions.csv: 42 pairs, 0 differ
[baseline] ok   regression series vs snapshot_summary.csv: 43 versions, 0 differ
[baseline] ok   regression districts vs q2_district_counts_by_snapshot.csv: 1204 rows, 0 differ
[baseline] ok   regression registrations vs registration_event_summary.csv: 93 months, 0 differ
[baseline] ok   regression deletions vs deletion_event_summary.csv: 81 months, 0 differ
[baseline] 30/30 control checks passed

$ sportatlas-etl bundle build && sportatlas-etl bundle verify <dir> && sportatlas-etl bundle publish <dir>
[bundle] 43 active snapshots, 16 deletion lists, 132036 rows -> r-faf7672ba90e
46 checks ok, 0 failed
[publish] revision r-faf7672ba90e published            (3,7 s; 132 036 реда в core.registration_fact)
[catalog] catalogue names loaded for r-faf7672ba90e: 5344 rows, 0 withheld
```

- Детерминизъм: две изграждания в различни директории дават еднакви `revision_id`, `content_hash` и хешове на всички 15 файла.
- Геометрии: `coverage_simplify` (GEOS 3.14.1), толеранс 150 m за общините (1,21 MB) и 200 m за областите (0,34 MB); 265 и 28 обекта, валидно покритие без процепи и припокривания, координати в рамките на България.
- Тестове: `backend` — 59 минали (ETL, публикуване, bootstrap, sync, базова линия, обхват); `data-analysis` — 72 от 72; `scripts/verify_reproducibility.py` — „98 artefacts compared, 0 differ“, а таблиците и графиките съвпадат байт по байт с комитнатите в `f04e727`.

Решения и отклонения в този етап:

1. **Категория на ред = категорията на префикса му.** Идентификаторът `s<най-малък префикс>` се извежда от съответствието префикс → канонично наименование. Ред с етикет-аномалия би се броил към категорията на префикса си и се отчита с предупреждение; в базовия архив такива редове няма (117 префикса, 110 категории, едно към едно).
2. **Прегледаните изключения се разпознават и от карантината.** На тази машина последният запис за ресурс 83954 в `sync_state.json` е HTML страница (временен отказ на портала), а прегледаният файл е по-ранното изтегляне в карантината. Правилото: HTML, HTTP грешка и празен отговор са временни (`pending`); ресурс е `reviewed_exclusion`, когато в карантината има файл със SHA-256 от списъка. Така човешкият преглед не изисква ново изтегляне, а при непроменени метаданни в портала прегледаният ресурс не се тегли отново при всяка синхронизация.
3. **Проверката за лични данни третира официалните имена от ЕКАТТЕ отделно.** Селища, кръстени на хора, съвпадат като текст с имена на представляващи от регистъра. Имената в `district/municipality/settlement.csv` и в GeoJSON се проверяват за произход (членство в класификатора), а не срещу индекса на чувствителните стойности; всички останали файлове се сканират срещу индекса.
4. **`conflict` при съпоставяне на заличаване** (в базовия архив няма такива) се записва като `unmatched` с предупреждение, вместо да блокира публикуването.
5. **`bundle publish --force`** позволява повторно зареждане на ревизия със същия идентификатор и различно съдържание (само за разработка); без него такъв опит е грешка.
6. **Класификация в `category_notes.json`:** „гимнастика → спортна гимнастика“ — преименуване; „тенис → тенис, падел, пикълбол“ — промяна на обхвата; двете смени на наименование на федерация (префикси 136 и 403) — преименуване. Това е преценка на агента по наличните данни и чака потвърждение от екипа.

### Корекции по SRS §12.1 (спецификация §18)

1. **Шест срещу осем номера.** От данните: 6 регистрационни номера имат повече от един установен ЕИК през времето (всичките шест са с валидна контролна цифра и в двете стойности). Още 2 номера имат редове с невалиден ЕИК, който не може да се възстанови от историята (правило `unknown`). Обединението е 8 номера — това е групата от ръчния преглед. Формулировката „8-те номера със сменен ЕИК“ в `identity_rules.md` беше неточна и е поправена (раздели 2 и 6). Исторически стойности на ЕИК не са променяни.
2. **120-те повторни появи.** 120 ЮЛ, от които 117 с поне един запис `confirmed` (75 само `confirmed`, 42 с двата статуса) и 3 само с `probable`; на ниво записи — 117 `confirmed` и 45 `probable`. Записано в `identity_rules.md` (раздел 5) и `historical_methodology.md` (раздел 7). Числото не се показва в приложението.
3. **Формулировка за личните данни.** В `privacy_and_provenance.md` „не се обработва“ е заменено с точното описание (изтегляне и четене = обработване; полетата не се пренасят и не се публикуват) и са описани действителните места на съхранение, включително карантината със старите копия. Същото уточнение е добавено в `EXECUTIVE_SUMMARY.md`.
4. **„Тенис“ във времето.** Под префикс 160 етикетът е „тенис“ във версиите от 03.2020 до 10.02.2026 (32 версии) и „тенис, падел, пикълбол“ от 04.05.2026 (3 версии). В проекцията `sport_snapshot_label` пази наименованието към всяка версия, а категорията е означена `scope_changed`; по-широкият обхват не се приписва назад.
5. **Произход.** Повторното изпълнение на анализа в тази сесия: `scripts/verify_reproducibility.py` при Git commit `09b7726` с некомитнати промени в работното дърво (рефакторингът от етап 1); `input_snapshot_index_sha256 = 95b2fb4f…8736b` и `outputs_digest = fbc44462…ad48f` — същите като записаните в `run_metadata.json` от първоначалния анализ (commit `31eeab2`). Независимо повторно изтегляне на данните за тази проверка не е правено: тя е върху същия локален кеш.

**AC-02, 1070 срещу 1073.** Суровият текст „София-град“ в полето за област се среща в 1073 реда на последната версия. При 3 от тях населеното място и общината са в друга област (2 в София-област, 1 в Бургас); правилото „двете съвпадащи полета надделяват“ ги отнася там с флаг `district_corrected`. Нормализираната стойност за област София (столица) и за Столична община е 1070.

### Етап 2 — Bootstrap и Compose

Направено: `ops/docker/etl.Dockerfile`, `api.Dockerfile`, `web.Dockerfile`, `nginx.conf`, `ops/db/init/01-api-role.sh`, `compose.yaml` (услуги `db`, `migrate`, `bootstrap`, `api`, `web`, профили `tools` и `scheduler`), `compose.test.yaml` (fixture стек със собствен том и директория), `.dockerignore` (в образите не влизат данни, тестове, архивният демографски код и скриптовете само за анализа). Образите `api` и `web` се изграждат в етапи 3 и 4.

Шестте изисквания към bootstrap (§8.2) — доказателства:

**(а) Тази машина, съществуващ кеш** — `docker compose up -d db migrate bootstrap` (реални данни, 08.12.2026):

```text
[bootstrap] step 2/9 reference: ekatte_archive_2025 cached (sha256 ok)        (и останалите 5 файла)
[bootstrap] step 3/9 discover: listing complete: 60 resources
[bootstrap] step 4/9 registry: incremental: planned 0, accepted 0, unchanged 0, quarantined 0, reviewed exclusions 0, failed 0, duplicates 0, vanished 0
[bootstrap] step 5/9 pipeline: inputs unchanged since the last successful run; skipped
[bootstrap] step 6/9 bundle: bundle r-faf7672ba90e already built and verified; reused
[bootstrap] step 7/9 publish: revision r-faf7672ba90e published
[bootstrap] step 8/9 catalog: catalogue names loaded for r-faf7672ba90e: 5344 rows, 0 withheld
[bootstrap] DONE revision r-faf7672ba90e published in 0m06s (status: ok, network requests: 4)

# второ пускане: 2 s, без нито една заявка
[bootstrap] step 1/9 preflight: source=portal offline=False catalog=on
[bootstrap] Bootstrap already completed (revision r-faf7672ba90e); skipping
```

**(б) Fixture режим** — `compose.test.yaml`, само синтетични данни; всеки сценарий започва от изтрит том и празна директория:

```text
--- 1 clean start (FIXTURE_SCENARIO=base) exit=0
[bootstrap] step 4/9 registry: backfill: planned 9, accepted 8, unchanged 0, quarantined 0, reviewed exclusions 1, failed 0, duplicates 0, vanished 0
[bootstrap] DONE revision r-947ed5ba1ce1 published in 0m02s (status: ok, network requests: 12)
--- 2 restart (skip) (FIXTURE_SCENARIO=base) exit=0
[bootstrap] Bootstrap already completed (revision r-947ed5ba1ce1); skipping
--- 3 source unavailable (FIXTURE_SCENARIO=source_down) exit=1
[bootstrap] FAILED at step 3/9 (discover): accepted files and the current revision (if any) are untouched
[bootstrap] ERROR source_unavailable: the portal API could not be reached (source_unavailable) | what to do: nothing was changed; check the connection and re-run `docker compose up bootstrap` (or `sportatlas-etl sync`)
--- 3b recovery (FIXTURE_SCENARIO=base) exit=0
[bootstrap] step 4/9 registry: backfill: planned 9, accepted 8, unchanged 0, quarantined 0, reviewed exclusions 1, failed 0, duplicates 0, vanished 0
[bootstrap] DONE revision r-bedd62c1a3ed published in 0m02s (status: ok, network requests: 12)
--- 4 interrupted download (FIXTURE_SCENARIO=interrupt_after:4) exit=1
[bootstrap] interrupted; accepted files and state are on disk, re-run to continue
accepted files on disk: 4
--- 4b resume (FIXTURE_SCENARIO=base) exit=0
[bootstrap] step 4/9 registry: incremental: planned 5, accepted 4, unchanged 0, quarantined 0, reviewed exclusions 1, failed 0, duplicates 0, vanished 0
[bootstrap] DONE revision r-8297c2305105 published in 0m02s (status: ok, network requests: 8)
--- 5 corrupted resource (FIXTURE_SCENARIO=truncated_resource) exit=2
[bootstrap] step 4/9 registry: backfill: planned 10, accepted 8, unchanged 0, quarantined 1, reviewed exclusions 1, failed 0, duplicates 0, vanished 0
[bootstrap] resource 900062 is excluded (unparseable_csv); the revision will be marked degraded
[bootstrap] DONE revision r-b95de12f741a published in 0m02s (status: degraded, network requests: 13)
--- 6 resource that cannot be downloaded (FIXTURE_SCENARIO=html_resource) exit=2
[bootstrap] step 4/9 registry: backfill: planned 10, accepted 8, unchanged 0, quarantined 1, reviewed exclusions 1, failed 0, duplicates 0, vanished 0
[bootstrap] INCOMPLETE 1 resource(s) could not be downloaded: 900061 (html_instead_of_csv). Nothing was published. What to do: re-run `docker compose up bootstrap` (only the missing files are downloaded), or set BOOTSTRAP_ALLOW_PA
```

Същите сценарии (и още: непълна пагинация, сменена схема, грешен тип, рязък спад на редовете, паралелно изпълнение, офлайн режим, прегледано изключение) са автоматични тестове в `backend/tests/etl/test_bootstrap.py` и `test_sync.py`.

**(в) Еднократно реално чисто зареждане** — празна временна директория извън репото и отделен Compose проект (`sportatlas-clean`) с празен том; каталогът изключен:

```text
clean bootstrap exit=0 wall=109s
[bootstrap] step 2/9 reference: ekatte_archive_2022 downloaded (sha256 ok)     (и останалите 5 файла — всичките съвпадат със закрепените хешове)
[bootstrap] step 3/9 discover: listing complete: 60 resources
[bootstrap] step 4/9 registry: backfill: planned 60, accepted 59, unchanged 0, quarantined 0, reviewed exclusions 1, failed 0, duplicates 1, vanished 0
[bootstrap] step 5/9 pipeline: profile.py ok in 11.1s - profile: inventory=59 analysis_snapshots=59 (active=43, deleted=16) active_rows=132036 deleted_rows=5399
[bootstrap] step 6/9 bundle: 43 active snapshots, 16 deletion lists, 132036 rows -> r-faf7672ba90e
[bootstrap] step 6/9 bundle: verify: 46 checks, 0 failed; privacy scan 0 findings
[bootstrap] step 7/9 publish: revision r-faf7672ba90e published
[bootstrap] DONE revision r-faf7672ba90e published in 1m44s (status: ok, network requests: 70)
```

- 70 заявки общо: 6 към НСИ, 4 към API-то на портала (набор, условия, две страници на списъка), 60 изтегляния; най-много една заявка в секунда. Изтеглени около 130 MB.
- Чистото зареждане дава **същата ревизия** `r-faf7672ba90e` като локалния кеш от анализа: идентификаторът зависи само от входовете, правилата и справочниците.
- Ресурс 83954 е разпознат като прегледано изключение още при първото изтегляне и не деградира ревизията.
- След проверката временната директория (59 сурови файла с лични данни) и томът на временната база са изтрити. Това е единственото пълно реално изтегляне в тази сесия.

Съответствие с §8.2: (1) всички исторически ресурси — (в); (2) ЕКАТТЕ и граници от НСИ — (в); (3) валидиране, нормализация, минимизация и публикуване — (а) и (в); (4) пропускане при следващ старт — (а) и (б.2); (5) прекъсване и неуспешни изтегляния без загуба — (б.3), (б.4), (б.6); (6) напредък и диагностика — логовете по-горе и `ops.app_state['bootstrap']`, който интерфейсът показва.

Бележка за потребителя на контейнерите: ETL услугите работят с UID/GID от `SPORTATLAS_UID`/`SPORTATLAS_GID` (по подразбиране 1000:1000; `make up` подава тези на текущия потребител). На macOS с Docker Desktop собствеността на файловете в директорията с данни остава на потребителя на хоста; `git status` остава чист.

### Етап 3 — API

Направено: `sportatlas_app/domain/` (контекст и ревизии, филтри, показатели, региони, история, преходи, събития, сравнения, спортове и федерации, каталог, версии и състояние), `sportatlas_app/api/` (приложение, схеми на отговорите, изграждане на справките, CSV експорт, кеш, ограничение на честотата, маршрути `meta`, `analytics`, `catalog`, `export`), `backend/openapi.json` (22 маршрута), `backend/scripts/bench.py`, услугата `api` в Compose.

- Всички агрегати са SQL върху `core.registration_fact` с параметризирани заявки; имената на колони за групиране и сортиране идват от фиксирани речници. Общите стойности се смятат със собствена заявка върху обединението.
- JSON маршрутите и CSV експортът минават през едни и същи функции в `api/reports.py`, затова носят едни и същи числа.
- Отговорът се валидира по Pydantic модел, сериализира се веднъж и се кешира като байтове по ключ (ревизия, маршрут, нормализирани параметри). `/clubs` никога не се кешира.
- Логът съдържа метод, шаблон на маршрута, статус и времетраене — без низ на заявката и без IP.

Доказателства:

```text
$ cd backend && .venv/bin/python -m pytest -q
162 passed                                   (ETL 55, семантика 19, API 75, поверителност 8, базова линия 2, обхват 3)

$ .venv/bin/mypy sportatlas_app      ->  Success: no issues found in 33 source files
$ .venv/bin/ruff check . && ruff format --check .   ->  чисто

$ SPORTATLAS_API_BASE=http://127.0.0.1:8765 make privacy-check        (реални данни, каталогът изключен)
[privacy-check] 1/5 analysis artefacts: check_public: scanned=127 findings=0 git_problems=0 exported=29/29
[privacy-check] 2/5 git-visible files: scanned 164, findings 0, private paths visible 0
[privacy-check] 3/5 bundle verify (r-faf7672ba90e): 46 checks, 0 failed
[privacy-check] 4/5 API crawl: 50 requests, findings 0
[privacy-check] 5/5 demographic fields: 29 files checked, findings 0
[privacy-check] RESULT: no findings
```

Базовата линия през API-то (`tests/baseline/test_baseline.py::test_baseline_through_the_api`, реални данни): 43/16/1; 4487/4481/109/111; 28/265/241/24/54/0; Столична 1070; 3830→4487, +657, +17,15%; 245→241; 739/725/675; преходите за всичките 42 двойки, сериите за 43-те версии, вписванията по месец и заличаванията по месец съвпадат с таблиците на анализа; сборът в CSV е равен на JSON.

Производителност — предварително измерване (окончателното, през nginx в Compose, е в етап 7): Apple M3 Pro, локален `uvicorn --workers 2`, PostgreSQL 19.0 в контейнер, 43 версии, 10 едновременни четци, смесени заявки към `overview`, `regions`, `history`, `compare`:

```text
COLD (first time each of 72 distinct requests is seen)      WARM (3 repetitions of the same requests)
route         n    p50 ms    p95 ms    max ms               route         n    p50 ms    p95 ms    max ms
overview     12      45.7      59.2      60.6               overview     36       6.9      40.1      44.9
regions      24      13.0      25.0      25.5               regions      72       8.1      18.5      23.3
history      24      12.2      27.7      31.7               history      72       8.6      21.1      24.5
compare      12      21.7      24.2      24.7               compare      36       6.9      25.0      27.5
all          72      18.4      55.9      60.6               all         216       8.0      24.5      44.9
target p95 <= 1000 ms: cold PASS (55.9 ms), warm PASS (24.5 ms)
```

Не е оптимизирано нищо: няма измерено тясно място.

Решения в този етап:

1. **Данните за източника (издател, набор, лиценз, адрес) идват от manifest-а на ревизията**, не от код или конфигурация на API-то: bundle-ът ги взима от отговора на портала.
2. **Каталогът работи само за текущата ревизия.** Сурогатните ключове не са сравними между ревизии, затова при публикуване имената на старата ревизия се изтриват; `/clubs?revision=<стара>` връща 403 `feature_disabled`.
3. **Търсенето в каталога не намира скрито наименование** и скритото наименование не се записва в базата (празен низ и `withheld = true`).
4. **`HEAD` и другите методи** връщат 405 в общия формат на грешките; поддържа се само `GET`.
5. Предупрежденията носят код и кратък текст на английски; интерфейсът показва български текст по кода.

### Етап 4 — Основен интерфейс

Направено: `frontend/` (Vite 8, React 19, TypeScript 5.9 strict, React Router 7, TanStack Query 5, Mantine 9, ECharts 6 със SVG renderer, Leaflet 1.9 + React Leaflet 5): скелет и навигация, тема „Атлас“ (`lib/colors.ts` е единственото място с цветове; тест го налага), типове на клиента от OpenAPI (`npm run openapi`), `state/urlState.ts`, общи компоненти (`ChartFrame`, `DataTable`, шестте състояния, филтри, „Копирай линк“, меню за експорт), страниците Общ преглед, Атлас, История, Сравнения, Спортове и федерации с профили, Клубове, Данни и методология, „Не е намерено“; услугата `web` (nginx, CSP `default-src 'self'`, SPA fallback, proxy към API); `e2e/` (Playwright + axe).

- Skill-ът `dataviz` е зареден преди кода за графиките. Палитрата от спецификацията е проверена с неговия валидатор: всички проверки минават; най-слабата двойка при далтонизъм е ΔE 10,1, при нормално зрение 18,2 (както е записано в спецификацията).
- Frontend-ът не съдържа формули за показатели: всички стойности, дялове, разлики и пропуски идват от API-то; клиентът форматира, подрежда и рисува.
- Нищо не се зарежда от външен адрес, няма бисквитки и `localStorage` (ESLint правило и E2E тест го проверяват).
- `/api/docs` е обикновена HTML страница, генерирана на сървъра от OpenAPI описанието. Причина: стандартният Swagger UI на FastAPI зарежда код от CDN, което противоречи на правилото „нищо от външен origin“.

Доказателства:

```text
$ cd frontend && npm run lint && npm run typecheck && npm run format:check && npx vitest --run
Tests  32 passed (32)                      (urlState, форматиране, classBreaks, svgExport, филтри, шестте състояния, отказ на шести обект, таблица)

$ E2E_BASE_URL=http://127.0.0.1:8080 npx playwright test --project=main --project=mobile --project=tablet     (РЕАЛНИ данни, стекът от `docker compose up`)
34 passed (16.6s)    +    4 passed (5.8s)

$ ./e2e/run.sh                                                                    (чист FIXTURE стек, синтетични данни)
41 passed (26.1s)      (main 34, mobile 2, tablet 2, revision 3)
```

E2E тестовете сравняват интерфейса с API-то на същия стек, не с константи: KPI картите, таблицата и картата на атласа (брой фигури = брой обекти в геометрията), панелът на региона, сериите, преходите, заличаванията, сравненията и профилите. Споделеният линк се отваря в нов контекст на браузъра без споделено състояние и връща същите числа.

### Етап 5 — Останалите функции

Реализирани и покрити от същите тестове: профили на спортни категории и федерации (карта и таблица, водещи територии, история с означена промяна на обхвата, свързани федерации, територии без вписване, история на наименованието, федерации със същото наименование под друг префикс); „Промени между версии“ и „Регистърни събития“; експорт на CSV, SVG и PNG от всяка графика и от картата (картата се изгражда от същия GeoJSON и същите класове, без screenshot библиотека); режим на промяна и drill-down в атласа; каталогът в двата режима.

| Критерий | Доказателство |
|---|---|
| AC-05 комбинирана категория, промяна на обхвата, федерации без сливане | `tests/domain/test_semantics.py::test_combined_category_is_one_category`, `::test_scope_change_is_flagged_and_labels_follow_the_version`, `::test_federations_with_the_same_name_are_never_merged`; на реалните данни: профилът на „тенис, падел, пикълбол“ показва „тенис“ за 32 версии до 10.02.2026 и бележка за разширен обхват от 04.05.2026 |
| AC-06 заличавания | `::test_deletion_events_are_unique_records_with_quality_flags`; базова линия през API-то: 739 / 725 / 675; E2E `history: transitions … and registry events` |
| AC-07 произволна двойка версии, 0→N | `::test_transitions_between_any_two_versions_use_end_states`, `::test_zero_to_n_has_a_difference_but_no_relative_change`; E2E `atlas change mode` |
| AC-09 сравнения 2–5, шести отказан, контекст без сумиране | `::test_compare_context_rows_are_separate_and_not_summed`, `test_limits_on_targets_and_filters`; E2E `compare: 2–5 objects…` |
| AC-11 CSV, PNG, SVG | `tests/api/test_api.py::test_csv_*`, `::test_formula_injection_is_neutralised`; E2E `exports.spec.ts` (BOM, CRLF, име на файла, PNG сигнатура, SVG със заглавие, единица, филтри, легенда, източник, атрибуция на НСИ) |
| AC-12 каталог и липса на демографски данни | `::test_catalog_off_returns_no_record_anywhere`, `::test_catalog_on_exposes_only_the_allowed_fields`, `::test_withheld_name_and_disabling_the_catalog`, `tests/privacy/*`, `tests/test_scope.py`; E2E `catalogue: fully unavailable when off…` (изключен във fixture стека, включен в локалния реален стек) |

Каталогът локално: при `CATALOG_ENABLED=true` (локалният `.env`) са заредени 5344 наименования за текущата ревизия; `/clubs` показва само позволените полета. При изключен флаг `catalog.club_name` е празна, `/api/v1/clubs` връща 403, точката в менюто липсва, а в образите и във frontend build-а няма наименования.

Решения в етапи 4 и 5:

1. **Параметър `district` в адреса на атласа** (извън таблицата в спецификацията) носи обхвата при drill-down към общините на една област; `region` остава избраният регион.
2. **Класове на картата:** границите следват геометрична прогресия между най-малката и най-голямата стойност и се закръглят до „кръгли“ числа (1, 2, 3, 5 × 10ⁿ), защото разпределението е силно несиметрично. В режим на промяна вътрешната граница е типичният размер на изменението (горен квартил), симетрично около нулата.
3. **Фигурите на картата не са в реда на табулацията** — съзнателно решение: регион се избира от полето „Регион на фокус“ или от таблицата (тестът за клавиатура го проверява).
4. **TypeScript 5.9 вместо 7.0:** `typescript-eslint` и `openapi-typescript` още не поддържат TypeScript 7; избрана е последната съвместима версия.
5. **Собствен компонент за съобщения** вместо `Alert` на Mantine, за да се използват само цветовете за състояния от схемата „Атлас“; стандартните цветови променливи на Mantine са пренасочени към схемата.
6. **Таблицата на сравненията е видима и под графиката**, не само зад превключвателя, защото носи A, B, разликата и относителната промяна.

### Етап 6 — Синхронизация

`sportatlas-etl sync` (режими `incremental`, `backfill`, `recheck`; `--dry-run`, `--replay-quarantine`, `--allow-partial`), правилата за публикуване, ревизии и задържане, `schedule`, лентата за по-нова ревизия и разделът „Състояние на обновяването“ са реализирани в етапи 1–5 и са покрити от `backend/tests/etl/test_sync.py` (14 теста), `tests/api/test_api.py::test_revision_handling_current_old_withdrawn_unknown` и `e2e/tests/revision.spec.ts`.

**Една реална incremental проверка към портала** (08.12.2026, локалният стек с реалните данни):

```text
$ docker compose run --rm etl sportatlas-etl sync --mode incremental
[sync] listing complete: 60 resources
[sync] incremental: planned 0, accepted 0, unchanged 0, quarantined 0, reviewed exclusions 0, failed 0, duplicates 0, vanished 0
[sync] checked: no new data (current revision r-faf7672ba90e is up to date)
exit=0

GET /api/v1/status → status ok · scheduler disabled · last_checked_at 2026-12-07T23:45:44Z · last_successful_publish_at 2026-12-07T23:08:24Z
                     latest_snapshot_label 2026-09-25 · resources {accepted: 59, reviewed_exclusion: 1} · runs: sync/incremental no_change (4 заявки)
```

4 заявки (набор, условия, две страници на списъка), нито едно изтегляне: в портала няма нов или променен ресурс спрямо 07.12.2026. Проверката промени само `last_checked_at`; датата на последното публикуване остана същата.

**Scheduler (изключен по подразбиране) и защита от масово изтегляне:**

```text
$ docker compose --profile scheduler run --rm scheduler
[scheduler] SYNC_SCHEDULER_ENABLED=false: the scheduler is disabled and exits without contacting the portal
$ docker compose run --rm etl sportatlas-etl sync --mode backfill
[sync] ERROR bulk_download_not_confirmed: --mode backfill downloads many files | what to do: add --i-understand-bulk-download if this is intended
```

**Сценарий 4 от SRS §13 — само във fixture режим** (`e2e/tests/revision.spec.ts`, синтетични данни): (1) нов валиден ресурс → публикувана е нова ревизия, обикновеното разглеждане показва новата версия, а старият споделен линк в нов контекст на браузъра връща същите числа и показва лентата „Налична е по-нова“; (2) повторна синхронизация → `no_change`, датата на последното публикуване не се променя; (3) нов повреден ресурс (отрязан CSV) → кодът на изход е 2, данните и числата остават същите, състоянието е `degraded` с код на причината `unparseable_csv`, без стойности от редове.

AC-13 по подточки: нова валидна версия публикува (`test_new_valid_version_publishes_a_new_revision_and_repeat_is_a_noop`); повторение без дубликат (същият тест); същият идентификатор с нов хеш (`test_same_id_changed_hash_…`); грешен тип, сменена схема, отрязан CSV (`test_malformed_new_resource_never_replaces_valid_data`); HTML (`test_html_instead_of_csv_is_pending_not_published`, `test_pending_resource_blocks_publication_…`); непълна пагинация и недостъпен източник с възстановяване (`test_source_down_and_incomplete_listing_keep_the_current_revision`); паралелно изпълнение (`test_concurrent_sync_is_rejected`).
