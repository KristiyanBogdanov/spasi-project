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
