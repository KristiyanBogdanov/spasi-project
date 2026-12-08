# Използвани библиотеки и образи

Версиите са фиксирани в `frontend/package-lock.json`, `e2e/package-lock.json`, `backend/pyproject.toml`, `data-analysis/pyproject.toml` и в Dockerfile-овете. Всяка библиотека остава под собствения си лиценз. Лицензите са взети от метаданните на инсталираните пакети на 08.12.2026.

## Интерфейс (влизат в изградения клиент)

| Пакет | Версия | Лиценз |
|---|---|---|
| react, react-dom | 19.3.1 | MIT |
| react-router-dom | 7.18.7 | MIT |
| @tanstack/react-query | 5.108.6 | MIT |
| @mantine/core, @mantine/hooks | 9.9.0 | MIT |
| echarts | 6.1.0 | Apache-2.0 |
| leaflet | 1.9.4 | BSD-2-Clause |

Leaflet се използва директно, в собствена малка обвивка. `react-leaflet` 5 не се използва: лицензът му (Hippocratic 2.1) не е стандартен отворен лиценз.

## Интерфейс – само за разработка и тестове

| Пакет | Версия | Лиценз |
|---|---|---|
| vite | 8.4.1 | MIT |
| @vitejs/plugin-react | 6.3.1 | MIT |
| typescript | 5.9.3 | Apache-2.0 |
| openapi-typescript | 7.13.0 | MIT |
| vitest | 5.1.2 | MIT |
| jsdom | 31.0.1 | MIT |
| @testing-library/react, jest-dom, user-event | 16.3.3, 8.0.0, 14.6.14 | MIT |
| eslint, @eslint/js, typescript-eslint, eslint-plugin-react-hooks, globals | 10.16.0, 10.0.1, 8.75.0, 7.1.1, 17.15.0 | MIT |
| prettier | 3.10.2 | MIT |
| postcss, postcss-preset-mantine, postcss-simple-vars | 8.5.34, 1.18.0, 7.0.1 | MIT |
| @types/react, @types/react-dom, @types/leaflet, @types/node | 19.3.3, 19.3.0, 1.9.23, 22.20.7 | MIT |
| @playwright/test | 1.65.2 | Apache-2.0 |
| @axe-core/playwright | 4.14.1 | MPL-2.0 |

## API (образ `api`)

| Пакет | Версия | Лиценз |
|---|---|---|
| fastapi | 0.165.2 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| SQLAlchemy | 2.1.10 | MIT |
| psycopg, psycopg-binary | 3.3.9 | LGPL-3.0-only |
| alembic | 1.20.1 | MIT |
| uvicorn | 0.56.0 | BSD-3-Clause |

## ETL (образ `etl`, допълнително)

| Пакет | Версия | Лиценз |
|---|---|---|
| pandas | 3.1.2 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause и съвместими (0BSD, MIT, Zlib, CC0-1.0) |
| pyarrow | 26.0.1 | Apache-2.0 |
| requests | 2.34.2 | Apache-2.0 |
| geopandas | 1.2.1 | BSD-3-Clause |
| shapely (с GEOS 3.14) | 2.2.0 | BSD-3-Clause (GEOS: LGPL-2.1) |
| pyproj (с PROJ) | 3.8.0 | MIT |
| pyogrio (с GDAL) | 0.13.0 | MIT |
| py7zr | 1.1.4 | LGPL-2.1-or-later |
| tzdata | 2026.6 | Apache-2.0 |

Само за аналитичния етап (`data-analysis/requirements.txt`, не влизат в образите): matplotlib 3.11.2, openpyxl 3.1.5, xlrd 2.0.2.

## Backend – само за разработка и тестове

| Пакет | Версия | Лиценз |
|---|---|---|
| pytest | 9.2.0 | MIT |
| httpx2 | 2.18.1 | BSD-3-Clause |
| ruff | 0.17.6 | MIT |
| mypy | 2.4.1 | MIT |
| pip-audit | 2.10.1 | Apache-2.0 |

## Образи и инструменти

| Образ / инструмент | Версия | Лиценз |
|---|---|---|
| `postgres` | 19.0 | PostgreSQL License |
| `python` | 3.13-slim (Python 3.13.18 при изграждането) | PSF License |
| `node` | 22-alpine (Node 22.23.5 при изграждането) | MIT |
| `nginxinc/nginx-unprivileged` | stable-alpine (nginx 1.30.6 при изграждането) | BSD-2-Clause |
| Docker Engine / Compose | 29.1.3 / v5.0.0 | Apache-2.0 |

LGPL библиотеките (psycopg, py7zr, GEOS) се използват като отделни, непроменени пакети.

Резултат от проверките за уязвимости на 08.12.2026: `npm audit` (frontend и e2e) – 0 уязвимости; `pip-audit` (backend среда) – няма известни уязвимости.
