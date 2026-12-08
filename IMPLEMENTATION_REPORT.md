# SportAtlas BG — отчет за реализацията

Дата: 08.12.2026 · клон `master` · седем локални commit-а за етапи 0–7 (етапи 4 и 5 са в един commit), **без push**.

## 1. Обобщение

**Направено.** Всички задължителни (MUST) модули от обхвата на версия 1: Общ преглед, Атлас (карта и таблица, режим на промяна, drill-down), История (серии, промени между версии, регистърни събития), Сравнения, Спортове и федерации с профили, Данни и методология; състояние в адреса и „Копирай линк“; CSV, SVG и PNG експорт; публичен API само за четене с OpenAPI; автоматичен, идемпотентен bootstrap; CLI за синхронизация; scheduler (реализиран, изключен по подразбиране); каталог на клубовете зад `CATALOG_ENABLED`.

**Как се стартира.** `docker compose up --build`, после <http://localhost:8080>. При чист clone първият старт изтегля и зарежда данните за около 2 минути; следващите го пропускат. Подробности в `README.md`.

**Проверено с реалните данни (локалният кеш от анализа, 43 версии, 132 036 реда):**

| Проверка | Резултат |
|---|---|
| `make test` | анализ 72/72 · backend 165/165 (вкл. базовата линия върху реалните данни) · frontend 32/32 |
| `make e2e` (fixture стек, вдигнат от нулата) | 41/41 |
| `make e2e-real` (локалният стек с реални данни) | 38/38 |
| `make lint` | ruff, mypy, ESLint, Prettier, tsc — чисто |
| `make privacy-check` (реални данни, каталогът изключен за обхождането) | 0 находки: 127 артефакта на анализа, 240 файла, видими за Git, + 12 файла на изградения клиент, 46 проверки на bundle-а, 50 заявки към API-то |
| `make verify-baseline` (в контейнера) | 30/30 контролни проверки |
| `make bench` (през nginx, 10 едновременни четци) | p95 69 ms без кеш, 22 ms със загрят кеш (цел ≤ 1 s) |
| Чисто реално зареждане (временна директория и база) | 109 s, 70 заявки, ревизия `r-faf7672ba90e` — същата като от локалния кеш |

**Не е направено.**

| Какво | Защо |
|---|---|
| Анимация на картата по версиите | COULD; оставена извън версия 1 |
| Ръчна проверка с клавиатура от човек и проверка с екранен четец | Направена е скриптирана проверка в истински браузър (Playwright) и автоматична с axe; проверка от човек и с екранен четец не е правена — вж. раздел 6 |
| Преглед на наименованията за каталога | Правно решение на екипа (L-02); списъкът с изключения е празен |
| Автоматично изтриване на суровите данни след срок | Срокът не е определен (L-01); има само ръчна команда `purge-raw` |
| Публичен хостинг, HTTPS, production конфигурация | Извън обхвата по решение D-02 |
| Проверка на Linux хост и в браузър, различен от Chromium | Тествано е само на macOS (Docker Desktop) и в Chromium |
| Снимки на екраните с реални данни в Git | Съзнателно: вж. раздел 5, точка 9 |

Освен основните spec документи (`IMPLEMENTATION_SPEC`, `SOFTWARE_REQUIREMENTS_SPEC`, `LEGAL_ANALYSIS`, `PROJECT_DEFINITION`), от `DATA_ANALYSIS_SPEC.md` е прегледана само структурата: той описва завършения анализ и е с най-нисък приоритет; методологията е взета от отчетите и от реалния код.

## 2. Какво е fixture и какво е реално

| Демонстрация | Данни |
|---|---|
| Локалният стек на `http://localhost:8080`, `verify-baseline`, `make bench`, `make e2e-real`, обхождането за лични данни, трите проверки на bootstrap (а) и (в), едната реална `sync` проверка | **реални** данни от портала и НСИ |
| `make e2e`, `backend` тестовете (освен маркера `baseline`), сценариите с грешки на bootstrap (б), сценарий 4 от SRS §13 (нова ревизия, повреден ресурс), тестовете за каталога, снимките в `docs/screenshots/` | **синтетични** данни (`etl/fixture_source.py`): измислен „портал“, измислени 3 области и 7 общини, генерирани имена и идентификатори |

Синтетичната география не е карта на България и интерфейсът го казва (лента „Демонстрационни синтетични данни“ и бележка до картата). Нито един fixture модул не е представен като работещ с реални данни.

## 3. Отворени въпроси за екипа

| № | Въпрос | Къде е записан |
|---|---|---|
| 1 | **Срок на съхранение на суровите данни** и основание за обработването им (администратор, чл. 6 GDPR). Кодът не прилага срок; има `purge-raw`. В карантината от анализа има и стари копия на 40 файла с лични данни. | `docs/decisions/L-01.md` |
| 2 | **Преглед на наименованията за каталога** (име на ЮЛ може да съдържа име на човек) и основание за показване на записи на ниво клуб. Каталогът е изключен по подразбиране; локално е включен за проверка. | `docs/decisions/L-02.md` |
| 3 | **Лицензионен режим на ЕКАТТЕ и границите на НСИ** преди публично публикуване (потвърден лиценз, уточнение от НСИ или обоснована преценка по Регламент (ЕС) 2023/138). | `docs/decisions/L-03.md`, `DATA_SOURCES.md` |
| 4 | **Условия за автоматизиран достъп до портала** (`robots.txt: Disallow: /` срещу публичен API) — преди да се включи scheduler-ът. | `docs/decisions/L-04.md` |
| 5 | **Оператор и контакт** (`OPERATOR_CONTACT` е празно; методологията показва „предстои да бъде определен“). | `docs/decisions/L-05.md` |
| 6 | **Хостинг** — извън обхвата на версия 1; изисква решенията по точки 1–5 и HTTPS. | — |
| 7 | Потвърждение на класификацията в `data-analysis/config/category_notes.json` (преименуване срещу промяна на обхвата) — преценка на агента по данните. | раздел 5, точка 6 |
| 8 | Дали в Git да влязат снимки на екраните с реални агрегати (сега са само локално). | раздел 5, точка 9 |

## 4. Решения D-01 – D-12

| № | Решение | Как е изпълнено |
|---|---|---|
| D-01 | Няма feature flag за географията | Няма `GEO_PUBLIC_ENABLED` и резервен режим; картата и кодовете са винаги налични; L-03 е документиран, не кодиран |
| D-02 | Изцяло локално, Docker Compose | `compose.yaml`; портът е само на `127.0.0.1`; няма production профил, HTTPS и deployment скриптове |
| D-03 | Няма seed с реални данни в Git | Данните идват от bootstrap; тестовете са със синтетични fixtures; `baseline` тестовете се пропускат без кеша |
| D-04 | Локално: каталогът включен, ръчна синхронизация | Локален некомитнат `.env` с `CATALOG_ENABLED=true`; `.env.example` държи `false` и `false` |
| D-05 | Mantine | Mantine 9.9 |
| D-06 | Spec документите извън репото | Не са копирани, комитвани или променяни; документацията в репото не препраща към тях |
| D-07 | MIT, „SportAtlas BG team“, 2026 | `LICENSE` |
| D-08 | Commit на етап в `master`, без push | 7 локални commit-а (етапи 4 и 5 са обединени в един — отклонение от „един commit на етап“); push не е правен |
| D-09 | В PostgreSQL няма ЕИК и номера | Сурогатни ключове `reg_key`/`entity_key`, изчислявани при всяко изграждане; тестове `test_surrogate_keys_and_no_identifier_leak`, `test_openapi_schema_and_database_have_no_demographic_or_identifying_fields` |
| D-10 | Ревизията е пълно, неизменно копие | Всички таблици с данни са по `revision_id`; `test_revision_handling_current_old_withdrawn_unknown` |
| D-11 | Федерация = префикс; категория = канонично наименование | `federation_id` = префикс; `sport_id` = `s` + най-малкия префикс; `test_federations_with_the_same_name_are_never_merged` |
| D-12 | Архивният демографски код не се използва | Не се импортира, не влиза в образите (`.dockerignore`); `backend/tests/test_scope.py` |

## 5. Допълнителни решения и отклонения

1. **Прегледаните изключения се разпознават и от карантината**; HTML/HTTP грешка/празен отговор са временни (`pending`), а не карантина. Причина: на тази машина последният запис за ресурс 83954 беше HTML страница, а прегледаният файл — по-ранно изтегляне. Така прегледът не изисква ново изтегляне и прегледаният ресурс не се тегли при всяка синхронизация.
2. **Малки разширения на аналитичния пакет** (обратно съвместими; 72-та теста и `verify_reproducibility.py` минават): работни директории и закрепен набор версии през променливи на средата, `run_sync(..., reviewed=…)`, запис на състоянието след всеки ресурс (продължаване след прекъсване), `Retry-After`, `reasons.py`, `reference.py`.
3. **Проверката за лични данни третира имената от ЕКАТТЕ по произход**, не по текст: селища, кръстени на хора, съвпадат с имена на представляващи.
4. **Една директория с данни съдържа или реални, или синтетични данни**; опит за смесване се отказва (`data_dir_mode_mismatch`). Не е в спецификацията; добавено, защото fixture режим върху реалния кеш би го замърсил.
5. **`/api/docs` е HTML страница без скриптове**, генерирана от OpenAPI: стандартният Swagger UI зарежда код от CDN, което противоречи на „нищо от външен origin“.
6. **Класификация в `category_notes.json`** („гимнастика → спортна гимнастика“ и двете смени на наименование на федерация — преименуване; „тенис → тенис, падел, пикълбол“ — промяна на обхвата) е преценка по данните и чака потвърждение.
7. **Leaflet директно, без `react-leaflet`**: версия 5 на `react-leaflet` е с лиценз Hippocratic 2.1, който не е стандартен отворен лиценз. Спецификацията допуска собствена обвивка.
8. **TypeScript 5.9 вместо 7.0**: `typescript-eslint` и `openapi-typescript` още не поддържат версия 7.
9. **Снимките в `docs/screenshots/` са от синтетичния стек.** Правилото „никакви реални регистърни данни в Git под никаква форма“ е приложено строго и към изображенията. Същите екрани с реалните данни са в `docs/screenshots/real/` — локално, игнорирани от Git (без страницата на каталога в документация за споделяне: тя показва реални наименования).
10. **Параметър `district` в адреса на атласа** за drill-down (липсва в таблицата на параметрите в спецификацията).
11. **nginx разрешава името на API-то при всяка заявка** (DNS на Docker): иначе след пресъздаване на контейнера `api` proxy-то сочи към стария адрес. Открито при финалната проверка.
12. **`make e2e-real` и `make bench` временно вдигат ограничението на заявките**: един E2E прогон прави около 500 заявки за половин минута от един адрес и надхвърля 300 в минута.
13. **`mypy` проверява `api`, `domain` и `db`; модулите в `etl/` са изключени** (pandas/geopandas без типове); за тях важат ruff и тестовете.
14. **`conflict` при съпоставяне на заличаване** се записва като `unmatched` с предупреждение (в базовия архив няма такива).
15. Каталогът работи **само за текущата ревизия** (сурогатните ключове не са сравними между ревизии).

Предложения за spec документите (не са променяни): да се добави параметърът `district`; да се запише правилото за временните грешки и за разпознаване на прегледани изключения от карантината; да се отбележи лицензът на `react-leaflet`; да се уточни дали изображения с агрегати са „данни“ за целите на правилото за Git.

## 6. Достъпност (NF-02)

Цел WCAG 2.2 AA, без претенция за сертификат.

- **Автоматично (axe, правила wcag2a/aa, 21a/aa, 22aa):** 13 изгледа — общ преглед, атлас (общини; режим на промяна; с отворен панел на регион), трите раздела на историята, сравнения (празно и с данни), спортове, федерации, профил, методология — **0 сериозни и критични находки** и на двата стека. Поправени по пътя: връзки в текст без подчертаване, вложени интерактивни елементи в картата, контраст на помощния текст.
- **Клавиатура (скриптиран сценарий в Chromium, `e2e/tests/a11y.spec.ts`):** първият Tab стига до „Към съдържанието“, което става видимо и мести фокуса към заглавието; фокусът е с видим контур; регион се избира от таблицата с Enter; сортирането на таблицата работи с Enter и обявява `aria-sort`; контейнерът на таблицата е означен и фокусируем; разделите се сменят със стрелки. **Проверка от човек не е правена.**
- **Съзнателни изключения:** (1) фигурите на картата не са в реда на табулацията — регион се избира от полето „Регион на фокус“ или от таблицата, която показва същите стойности; (2) графиките на ECharts не се обхождат точка по точка с клавиатура — всяка има таблица със същите стойности и `aria-label`; (3) подсказките при посочване в картата и графиките не са достъпни от клавиатура — стойностите са в таблицата; (4) бутоните за мащаб на Leaflet са с английски етикети по подразбиране.
- **Не е проверено:** екранен четец; увеличение 200–400%; режим на висок контраст.
- Значение никога само чрез цвят: нулата е със щриховка и текст, неизвестното — отделен ред с текст, ръст и спад — със знак, символ и дума; `prefers-reduced-motion` изключва анимациите.

## 7. Сигурност (NF-04, AC-14)

| Проверка | Резултат |
|---|---|
| Параметризирани заявки; имена на колони само от фиксирани речници | `domain/*`; `test_sql_injection_attempts_are_plain_invalid_parameters` (4 входа × 8 маршрута) |
| Ограничения на входа (изброими стойности, дължини, до 50 филтъра, 2–5 обекта, страница ≤ 100) | `test_invalid_parameters_are_rejected_before_any_query` (19 случая), `test_limits_on_targets_and_filters` |
| Роля само за четене | `test_api_role_cannot_write` (9 оператора, вкл. със сменен `default_transaction_read_only`) |
| CSV инжекция | `test_formula_injection_is_neutralised`, `test_csv_quotes_text_and_guards_cells` |
| SVG инжекция | `frontend/src/lib/lib.test.ts` („escapes every piece of text“) |
| Без stack trace и стойности в грешките; логове без низ на заявката и IP | `test_errors_never_leak_internals`, `test_catalog_names_are_never_cached_and_never_logged` |
| Ограничение на честотата | `test_rate_limit_answers_429_with_retry_after`, `test_rate_limiter_and_trusted_proxy` |
| Външни заявки само към адресите в `sources.json`; безопасно разархивиране | `etl/reference.py` (проверка на пътищата и размера) |
| Заглавия | CSP `default-src 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`; базата без публикуван порт; интерфейсът само на `127.0.0.1` |
| `npm audit` (frontend, e2e) | 0 уязвимости (08.12.2026) |
| `pip-audit` (backend среда) | няма известни уязвимости |
| Тайни в Git | няма; `.env` е игнориран; паролите в `.env.example` са заместители за локална база без публикуван порт |

## 8. Производителност (NF-03)

Машина: Apple M3 Pro (11 ядра, 36 GB), macOS, Docker Desktop 29.1.3. Стек: `docker compose up` (nginx → uvicorn с 2 процеса → PostgreSQL 19.0), реалните данни (43 версии, 132 036 реда), 10 едновременни четци, смесени заявки към `overview`, `regions`, `history`, `compare`; „COLD“ са комбинации от параметри, които сървърът не е виждал.

```text
machine: arm64 Darwin 25.3.0, python 3.13.3
target: http://127.0.0.1:8080  revision r-faf7672ba90e  data mode portal  readers 10

COLD (first time each of 72 distinct requests is seen)
route         n    p50 ms    p95 ms    max ms
overview     12      68.5      75.7      83.0
regions      24      22.0      44.2      51.6
history      24      18.8      28.9      38.6
compare      12      25.9      29.3      29.5
all          72      23.7      69.4      83.0

WARM (3 repetitions of the same requests)
route         n    p50 ms    p95 ms    max ms
overview     36       9.9      40.8      43.7
regions      72       9.8      17.6      22.0
history      72       8.6      17.7      22.0
compare      36       7.8      19.1      21.1
all         216       9.3      22.0      43.7

target p95 <= 1000 ms: cold PASS (69.4 ms), warm PASS (22.0 ms)
```

Първо полезно изобразяване (KPI картите на началната страница видими, празен кеш на браузъра, 5 опита, локално): 181–207 ms (цел ≤ 3 s). Нищо не е оптимизирано: няма измерено тясно място.

## 9. Версии

Образи: `postgres:19.0`; `python:3.13-slim` (3.13.18); `node:22-alpine` (22.23.5, само за изграждане); `nginxinc/nginx-unprivileged:stable-alpine` (nginx 1.30.6). Библиотеките с точните версии и лицензи са в `THIRD_PARTY_NOTICES.md`; lockfile-ове: `frontend/package-lock.json`, `e2e/package-lock.json`; фиксирани версии в `backend/pyproject.toml` и `data-analysis/pyproject.toml`.

## 10. Изисквания: статус, място в кода, доказателство

Статус: **tested** — реализирано и покрито с автоматичен тест; **implemented** — реализирано, проверено ръчно или частично; **blocked** / **omitted** — с причина. Тестовете са в `backend/tests/` (`domain/test_semantics.py` = S, `api/test_api.py` = A, `etl/test_*.py` = E, `privacy/` = P, `baseline/` = B) и в `e2e/tests/` (= e2e).

### Функционални

| ID | Статус | Къде | Доказателство |
|---|---|---|---|
| FR-D01 | tested | `pages/Overview.tsx`, `api/reports.py::overview` | S `test_kpis_match_truth_for_every_version`; B; e2e „main path“ |
| FR-D02 | tested | `Overview.tsx` (топ 10, връзка към профил и списък) | e2e „main path“ |
| FR-D03 | tested | `Overview.tsx` (топ 10 области, „Към атласа“) | e2e „main path“ |
| FR-D04 | tested | `HistoryLineChart` (запълване, пропуски, избрана точка) | e2e „selecting another version…“; S `test_history_has_no_interpolation…` |
| FR-A01 | tested | `components/map/ChoroplethMap.tsx`, `/geometry/{level}` | e2e „atlas: map, table and totals agree“ (брой фигури = брой обекти) |
| FR-A02 | tested | `pages/Atlas.tsx`, `components/filters` | e2e „atlas filters, metric, region panel…“ |
| FR-A03 | tested | `domain/metrics.py`, `regions.py` | S `test_combined_category_is_one_category` (разнообразие спрямо филтрите) |
| FR-A04 | tested | режим на промяна в `Atlas.tsx`, `regions_table(..., b)` | e2e „atlas change mode“; S `test_zero_to_n…` |
| FR-A05 | tested | `lib/classBreaks.ts`, `MapLegend` | `lib.test.ts` (класове, общи граници, симетрия) |
| FR-A06 | tested | `components/map/RegionPanel.tsx` | e2e „atlas filters, metric, region panel, drill-down…“ |
| FR-A07 | tested | таблицата на атласа, ред „Неизвестна география“, CSV | S `test_regions_keep_zero_and_unknown_apart`; e2e (сбор + неизвестни = общо) |
| FR-A08 | tested | връзка към `/clubs` или към официалния набор | e2e „catalogue…“; `RegionPanel.tsx` |
| FR-H01 | tested | `pages/History.tsx` (серии), `/history` | S `test_history_series_by_dimension`; e2e „history: up to five series“ |
| FR-H02 | tested | до 5 серии, таблица, CSV, без двойни оси | A `test_limits_on_targets_and_filters`; e2e |
| FR-H03 | tested | `domain/history.py` (`gap_intervals`, `missing_months`) | S `test_history_has_no_interpolation…` |
| FR-H04 | tested | `domain/transitions.py`, раздел „Промени между версии“ | S `test_transitions_between_any_two_versions…`, `…region_filter_separates_moves…`; B (42 двойки) |
| FR-H05 | tested | `domain/events.py`, раздел „Регистърни събития“ | S `test_registration_events…`, `test_deletion_events…`; e2e |
| FR-H06 | tested | трите числа с определенията им | B (739 / 725 / 675); e2e „history: transitions … and registry events“ |
| FR-C01 | tested | `pages/Compare.tsx`, `domain/compare.py` | e2e „compare: 2–5 objects…“ |
| FR-C02 | tested | контекстни редове, които не се сумират | S `test_compare_context_rows_are_separate_and_not_summed` |
| FR-C03 | tested | A, B, разлика, относителна промяна | S `test_zero_to_n…`; e2e |
| FR-C04 | tested | всички показатели и дял от обхвата; CSV и линк | A `test_every_export_report_is_served[compare]`; e2e |
| FR-S01 | tested | `pages/CategoryList.tsx`, `domain/sports.py::listing` | S `test_share_uses_the_selection_as_denominator…`; e2e |
| FR-S02 | tested | `pages/CategoryProfile.tsx` | e2e „main path“ (профил на категория) |
| FR-S03 | tested | префикс, федерации със същото име, промяна на обхвата | S `test_federations_with_the_same_name…`, `test_scope_change_is_flagged…` |
| FR-S04 | tested | връзки към история; бележка „не удостоверяват…“ | e2e „main path“ (текстът е видим) |
| FR-K01 | tested (синтетични) | `domain/clubs.py`, `pages/Clubs.tsx` | A `test_catalog_on_exposes_only_the_allowed_fields`; локално работи с реалните наименования |
| FR-K02 | tested | само позволените полета | A (същият тест: без ЕИК, номер, контакти, ключове) |
| FR-K03 | tested | флаг, 403, липса на имена при изключен | A `test_catalog_off_returns_no_record_anywhere`, `test_withheld_name_and_disabling_the_catalog`; P |
| FR-M01 | tested | `pages/Methodology.tsx`, `/metadata` | A `test_health_capabilities_status_metadata`; e2e |
| FR-M02 | implemented | календар, пропуски, дубликати, ретроспективни, изключени ресурси | e2e (календарът е видим; изключеният ресурс — във `revision.spec.ts`) |
| FR-M03 | implemented | речник и ограничения (`i18n/methodology.ts`), бележки до графиките | преглед на текста от екипа е препоръчителен |
| FR-M04 | tested | „Състояние на обновяването“, `/status` | e2e „main path“, `revision.spec.ts` |
| FR-X01 | tested | `state/urlState.ts`, „Копирай линк“ | `urlState.test.ts`; e2e „copied link…“, „unknown revision…“, `revision.spec.ts` |
| FR-X02 | tested | `api/csv_export.py` (15 отчета) | A `test_csv_*`; e2e `exports.spec.ts` |
| FR-X03 | tested | `lib/svgExport.ts`, `ExportMenu` | `lib.test.ts`; e2e `exports.spec.ts` (PNG сигнатура, SVG съдържание) |

### Бизнес правила

| ID | Статус | Къде | Доказателство |
|---|---|---|---|
| BR-01 | tested | `metrics.py` (`count(*)`); ред без номер остава с `reg_key = NULL` | S `test_kpis…`; E `test_row_without_valid_number_is_kept_as_unknown` |
| BR-02 | tested | `count(DISTINCT entity_key)` върху обединението | S `test_double_registration…`, `test_invalid_identifier_never_becomes_an_entity`; E `test_entity_rules…` |
| BR-03 | tested | `diversity`; етикет към версията | S `test_combined_category…`, `test_scope_change…` |
| BR-04 | tested | `regions.py` (всички единици, нула срещу неизвестно) | S `test_regions_keep_zero_and_unknown_apart` |
| BR-05 | tested | `metrics.share` | S `test_share_uses_the_selection_as_denominator_and_null_for_zero` |
| BR-06 | tested | `transitions.py`, баланс | S; B; проверка `balance_consecutive_versions` в `bundle verify` |
| BR-07 | tested | `metrics.delta_pct` | S `test_zero_to_n_has_a_difference_but_no_relative_change` |
| BR-08 | tested | етикет и точност от заглавието; годишна стойност; `null` за липса | S `test_history_has_no_interpolation_and_years_without_versions_are_null` |
| BR-09 | tested | `registration_event` (по един ред на номер) | S `test_registration_events_are_deduplicated_by_number`; B |
| BR-10 | tested | `deletion_event`, `deletion_observation`; 120-те не се показват | S `test_deletion_events…`; E `test_deletion_events`; корекция 2 в раздел 11 |
| BR-11 | tested | `sportatlas.geo` (без приблизително съпоставяне); бележка за референтните граници | тестовете на анализа; предупреждение `historical_on_reference_boundaries` |
| BR-12 | tested | няма демографски код и показатели | A `test_unknown_snapshot_route_and_population_requests`; P; `test_scope.py` |
| BR-13 | tested | версии на правилата в manifest-а; непознатото остава непознато | E `test_categories_federations_and_scope_change`, сценарий `schema_change_resource` |
| BR-14 | tested | няма процент на заличаване, „закрити клубове“, прогнози | S (забранени думи); e2e (текстът на страницата) |

### Синхронизация

| ID | Статус | Къде | Доказателство |
|---|---|---|---|
| SY-01 | tested | `sync_runner.discover`, `PoliteSession` | E `test_incomplete_pagination…`, `test_source_down…`; реалните изпълнения |
| SY-02 | tested | `run_sync`, `validation.py` | E сценарии `html_resource`, `wrong_type_resource`, `changed_hash`; `test_recheck_detects_a_silent_edit…` |
| SY-03 | tested | трите поколения схема; спад над 50% | fixture версиите A1/A2/A3; E `row_drop_resource`, `schema_change_resource` |
| SY-04 | tested | pipeline + `bundle verify` (качество и лични данни) | E `test_verify_*`; B |
| SY-05 | tested | `publish.py` (една транзакция), три отделни момента | E `test_failed_publish_rolls_back…`, `test_no_new_data_is_checked_but_not_published` |
| SY-06 | tested | ревизии, дубликати, `missing` | E `test_same_id_changed_hash…`, `test_same_content_under_new_id…`, `test_vanished_resource…` |
| SY-07 | tested | `reviewed_exclusions.json`, `inventory.reconcile_reviewed` | E `test_unreviewed_wrong_file_degrades_and_review_restores`; реално: ресурс 83954 |
| SY-08 | tested | `advisory_lock`, `ops.sync_run` | E `test_parallel_run_is_rejected`, `test_concurrent_sync_is_rejected` |
| SY-09 | tested (частично) | `etl/reference.py`, закрепени хешове | приемането при съвпадащ хеш е проверено реално; отказът при различно съдържание е в кода (`reference_changed`), без отделен автоматичен тест |

### Нефункционални

| ID | Статус | Бележка и доказателство |
|---|---|---|
| NF-01 | tested | e2e `layout.spec.ts` на 360 и 768 px; основният проект на 1280 px |
| NF-02 | implemented | axe без сериозни находки; скриптирана клавиатура; ръчна проверка от човек липсва (раздел 6) |
| NF-03 | tested | раздел 8 |
| NF-04 | tested | раздел 7; HTTPS не е приложим за локалната версия |
| NF-05 | tested | P; `make privacy-check` върху реалните данни |
| NF-06 | tested | една команда; детерминистичен bundle (`test_two_builds_are_byte_identical`); еднаква ревизия при чисто зареждане |
| NF-07 | tested | rollback при неуспех, заключване, `/healthz`, `/readyz`; резервно копие — описано в README |
| NF-08 | implemented | източник, версия и ревизия под всяка справка и във всеки експорт; „неофициално“ на всяка страница |
| NF-09 | tested | типове от OpenAPI; формулите са само в `domain/`; `make lint` |
| NF-10 | implemented | локално, по решение на екипа (D-02); публично внедряване не е правено и не се твърди |

### Приемни тестове

| ID | Статус | Доказателство |
|---|---|---|
| AC-01 | tested | B: 43 / 16 / 1; `2026-09-25`: 4487, 4481, 109, 111 |
| AC-02 | tested | B: 28 / 265 / 241 / 24 / 54 / 0; Столична 1070 (1073 в суровия текст — обяснено в раздел 11); S за неизвестното |
| AC-03 | tested | B: 3830 → 4487, +657, +17,15%; 245 → 241; 2023 и 2024 са `null`; за 2022 — версията от април |
| AC-04 | tested | S `test_double_registration…`, `test_invalid_identifier…` |
| AC-05 | tested | S `test_combined_category…`, `test_scope_change…`, `test_federations_with_the_same_name…` |
| AC-06 | tested | B: 5399 → 739, 725, 675; S `test_deletion_events…` |
| AC-07 | tested | S `test_transitions_between_any_two_versions…`, `test_zero_to_n…`; A (ред на A и B) |
| AC-08 | tested | e2e „atlas…“ (карта, таблица, CSV, нула и неизвестно, drill-down и назад, връзки с филтри); проверки на геометрията в `bundle verify` |
| AC-09 | tested | e2e „compare…“, „history: up to five series…“ |
| AC-10 | tested | e2e „copied link…“, „unknown revision…“, `revision.spec.ts`; A `test_revision_handling…` (вкл. изтрита ревизия → 410) |
| AC-11 | tested | A `test_csv_*`; e2e `exports.spec.ts` |
| AC-12 | tested | A, P, `test_scope.py`; e2e „catalogue…“ |
| AC-13 | tested | E `test_sync.py`, `test_bootstrap.py`; e2e `revision.spec.ts` |
| AC-14 | tested | раздел 7 |
| AC-15 | tested | e2e „main path“, `layout.spec.ts`, `a11y.spec.ts`, `states.spec.ts` |
| AC-16 | tested | раздел 11, етап 2 (три проверки на bootstrap); `make e2e` вдига стека от нулата; снимки в `docs/screenshots/` |

## 11. Дневник по етапи (доказателства с реалните изходи)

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

### Етап 7 — Качество и предаване

Финални проверки на 08.12.2026 (реални изходи):

```text
$ make test
72 passed in 1.12s                         (data-analysis)
165 passed in 97.29s                       (backend; вкл. tests/baseline върху реалния кеш)
Tests  32 passed (32)                      (frontend)

$ make lint                                -> exit 0   (ruff, ruff format, mypy: "no issues found in 34 source files", eslint, tsc, prettier)

$ make e2e                                 (fixture стек: down -v, празна директория, build, bootstrap, тестове)
41 passed (29.8s)

$ make e2e-real                            (локалният стек с реалните данни)
38 passed (21.8s)

$ make verify-baseline                     (в контейнера etl)
[baseline] bundle r-faf7672ba90e: 46 structural checks, 0 failed
[baseline] 30/30 control checks passed

$ make privacy-check                       (API-то с изключен каталог за обхождането)
[privacy-check] 1/5 analysis artefacts: check_public: scanned=127 findings=0 git_problems=0 exported=29/29
[privacy-check] 2/5 git-visible files: scanned 240 (+12 built frontend files), findings 0, private paths visible 0
[privacy-check] 3/5 bundle verify (r-faf7672ba90e): 46 checks, 0 failed
[privacy-check] 4/5 API crawl: 50 requests, findings 0
[privacy-check] 5/5 demographic fields: 31 files checked, findings 0
[privacy-check] RESULT: no findings
```

Проверка на чиста среда: `make e2e` изтрива тома и директорията на тестовия проект и вдига стека наново във fixture режим при всяко пускане; реалният чист път е доказан в етап 2 (в).

Намерени и поправени при финалната проверка: nginx пазеше стария адрес на `api` след пресъздаване на контейнера; ограничението на заявките прекъсваше E2E върху реалния стек; `react-leaflet` с нестандартен лиценз; fixture режим можеше да пише в директория с реален кеш.

Документация: `README.md`, `LICENSE`, `DATA_SOURCES.md`, `THIRD_PARTY_NOTICES.md`, `docs/architecture.md`, `docs/decisions/L-01…L-05.md`, `docs/screenshots/` (13 екрана от синтетичния стек), `backend/openapi.json`.
