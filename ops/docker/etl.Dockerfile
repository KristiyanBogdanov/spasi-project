# ETL image: bootstrap, sync, scheduler and manual tools. Contains code and configuration only - no data.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp

WORKDIR /app
COPY data-analysis/pyproject.toml data-analysis/pyproject.toml
COPY data-analysis/sportatlas data-analysis/sportatlas
COPY data-analysis/scripts data-analysis/scripts
COPY data-analysis/config data-analysis/config
COPY backend/pyproject.toml backend/alembic.ini backend/
COPY backend/alembic backend/alembic
COPY backend/sportatlas_app backend/sportatlas_app
RUN pip install -e "./data-analysis[geo]" -e "./backend[etl]" \
    && python -c "import sportatlas, sportatlas_app, geopandas, py7zr, shapely; assert shapely.geos_version >= (3, 12)"

ARG GIT_COMMIT=unknown
ENV SPORTATLAS_GIT_COMMIT=${GIT_COMMIT} \
    SPORTATLAS_DATA_DIR=/data

# Unprivileged by default; compose passes the host UID/GID so files in the data directory stay accessible.
USER 10001:10001
CMD ["sportatlas-etl", "status"]
