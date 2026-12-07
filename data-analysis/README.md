# SportAtlas BG – анализ на данните

Откриване, профилиране, историческа реконструкция и изследователски анализ на „Регистър на спортните клубове по чл. 9, ал. 1, т. 1 от ЗФВС“ от портала за отворени данни ([набор](https://data.egov.bg/data/view/c922915a-3b2b-41ef-9dcc-a4d72c2263e7)). Курсов проект по СПАСИ, вариант 1 – Open Data Reuse.

Започнете от [`reports/EXECUTIVE_SUMMARY.md`](reports/EXECUTIVE_SUMMARY.md). Уеб приложението не е част от този етап.

## Входни данни

| Вход | Откъде | Къде се пази |
|---|---|---|
| 60 ресурса на набора (CSV) | API на data.egov.bg | `data/raw/private/egov/` |
| Два локални еталонни файла към 25.09.2026 | предоставени от екипа: `Регистър на спортните клубове - към 25.09.2026.csv`, `Заличени спортни клубове - към 25.09.2026.csv` | `data/raw/private/local_reference/` |
| ЕКАТТЕ (архиви 2022–2025) и граници на общини и области | НСИ, НРНМ | `data/raw/private/nsi/` |
| Население към 31.12 (само за незадължителния модул) | НСИ | `data/raw/private/nsi/population/` |

Суровите данни съдържат лични данни и **не са в Git**. Без тях `run_all.py` не може да се изпълни; изтеглят се с командите за обновяване на кеша.

## Настройка

Изисква Python 3.13 (тествано с 3.13.3).

```bash
cd data-analysis
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Команди

### Анализ върху кешираните входове (без мрежа)

```bash
.venv/bin/python scripts/run_all.py                     # Core: profile → normalize → history → analyze → check_public
.venv/bin/python scripts/run_all.py --with-population   # + незадължителен NSI модул
```

Отделните стъпки могат да се пускат и поотделно, в този ред:

| Стъпка | Какво прави | Основни изходи |
|---|---|---|
| `scripts/profile.py` | Манифест, хронология, профилиране, история на схемата, проверки за качество | `resource_manifest.csv`, `snapshot_timeline.csv`, `profiling_summary.csv`, `schema_history.csv`, `quality_checks.csv` |
| `scripts/normalize.py` | Юридически лица, география, спорт, федерации, съпоставяне на заличаванията | `geography_mapping.csv`, `sport_mapping.csv`, `federation_mapping.csv`, `identity_quality.csv`, `deletion_match_summary.csv` |
| `scripts/history.py` | Преходи между версиите, събития, годишни серии | `snapshot_summary.csv`, `snapshot_transitions.csv`, `registration_event_summary.csv`, `deletion_event_summary.csv` |
| `scripts/analyze.py` | Въпроси Q1–Q11: таблици, графики, открития | `q*.csv`, `figures/q*.png`, `findings.csv` |
| `scripts/population.py` | Незадължително: клубове на 10 000 души | `population_manifest.csv`, `population_coverage.csv`, `reports/private/optional_nsi/` |
| `scripts/check_public.py` | Изнася агрегатите в `data/public/` и сканира публичните файлове за лични данни | `public_export_check.csv` |

Целият анализ отнема около 35 секунди.

### Обновяване на кеша (с мрежа)

```bash
.venv/bin/python scripts/discover.py                       # списък на ресурсите и метаданни
.venv/bin/python scripts/fetch.py --mode backfill \
    --local-input <папка с двата локални CSV> --cross-check-api
.venv/bin/python scripts/fetch.py                          # по-късно: само нови или променени ресурси
.venv/bin/python scripts/fetch.py --mode recheck           # пълна проверка на хешовете
.venv/bin/python scripts/fetch.py --replay-quarantine      # повторна валидация на спрените файлове, без мрежа
.venv/bin/python scripts/fetch_reference.py                # ЕКАТТЕ и граници (НСИ)
.venv/bin/python scripts/population.py --fetch             # население (НСИ), незадължително
```

Заявките са с ограничение 1 в секунда, с timeout и до 3 повторения. Използва се само документираният API на портала; `robots.txt` на портала забранява обхождането на HTML страниците и то не се прави.

### Тестове и възпроизводимост

```bash
.venv/bin/python -m pytest                          # 72 теста; интеграционните се пропускат без кеша
.venv/bin/python scripts/verify_reproducibility.py  # пуска анализа два пъти и сравнява всички изходи
```

Резултат при последното изпълнение: 72 от 72 теста минават; 0 разлики между две изпълнения.

## Структура

```text
data-analysis/
  README.md
  requirements.txt          # фиксирани версии
  pytest.ini
  .gitignore                # изключва суровите и частните данни
  config/
    sources.json            # източници, HTTP настройки, имена на локалните файлове
    export_policy.json      # позволени и забранени полета, списък на публичните таблици
  sportatlas/               # библиотека
    common.py  titles.py  validation.py  sync.py  portal.py     # откриване и изтегляне
    parsing.py  profiling.py  normalize.py                      # четене и стойности
    identity.py  geo.py  history.py                             # ключове, география, преходи
    population.py  privacy.py  viz.py                           # NSI модул, проверки, графики
  scripts/                  # команди (вж. по-горе)
  tests/                    # само синтетични данни + интеграционни проверки върху изходите
  data/
    raw/private/            # оригинални файлове, състояние на синхронизацията, карантина   (без Git)
    processed/private/      # почистени таблици за анализа                                  (без Git)
    public/                 # одобрени агрегирани таблици + public_manifest.csv
  reports/
    EXECUTIVE_SUMMARY.md    # начало
    *.md                    # 12 тематични отчета
    tables/                 # всички таблици, findings.csv, run_metadata.json
    figures/                # 9 графики (PNG)
    private/                # редове с флагове, преглед на съпоставянето, изходи на NSI модула (без Git)
```

### Съответствие с имената от спецификацията

| В спецификацията | Тук |
|---|---|
| `discover`, `fetch`, `profile`, `analyze` | `scripts/discover.py`, `fetch.py`, `profile.py`, `analyze.py`; нормализацията и историята са отделни стъпки `normalize.py` и `history.py` |
| `backfill`, `incremental` | `fetch.py --mode backfill`, `fetch.py --mode incremental`; допълнително `recheck` |
| `--with-population` | `run_all.py --with-population` или самостоятелно `population.py` |
| карантина за невалидни редове | `reports/private/quarantine_rows.csv` (редове с флагове) и `data/raw/private/egov/quarantine/` (отхвърлени файлове) |
| `match_review.csv` | `reports/private/match_review.csv` |
| таблици от §3–§9 | всички са в `reports/tables/` със същите имена |

## Конвенции

- Идентификаторите се четат като текст; водещите нули се пазят.
- Времената на изтегляне са в UTC. Датите в регистъра са календарни дати без час; времената на публикуване от портала се тълкуват в `Europe/Sofia`.
- Изходите са детерминирани: сортирани редове, без случайни стойности. Времеви печати има само в `run_metadata.json` и `public_export_check.csv`.
- Версии: код `0.1.0`, правила за идентичност `identity-1.0`, нормализация `mapping-1.0`, политика за експорт `1.0.0`. Хешът на входа и сборният хеш на изходите са в `reports/tables/run_metadata.json`.
- Отчетите са на български, кодът – на английски.

## Лични данни

Регистърът съдържа имена, телефони, имейли и адреси. Тези полета не се пренасят в обработените таблици и не се появяват в отчети, тестове и конзолни съобщения. `check_public.py` връща грешка, ако открие такава стойност в публичен файл. Подробности: [`reports/privacy_and_provenance.md`](reports/privacy_and_provenance.md).

## Източници и условия

- Спортен регистър: Министерство на младежта и спорта, чрез data.egov.bg, CC0.
- ЕКАТТЕ, граници и население: Национален статистически институт, при посочване на източника; границите са по данни на АГКК. Таблиците с население не се разпространяват – вж. [`reports/optional_nsi_report.md`](reports/optional_nsi_report.md).
