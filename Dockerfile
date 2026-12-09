# syntax=docker/dockerfile:1
# ---------- frontend build ----------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY app/frontend/package.json app/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/frontend/ ./
RUN npm run build

# ---------- python runtime ----------
FROM python:3.13-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SPORTATLAS_DATA_DIR=/data \
    SPORTATLAS_CONFIG_DIR=/app/data-analysis/config \
    SPORTATLAS_STATIC_DIR=/app/static \
    PORT=8080
WORKDIR /app
COPY data-analysis/pyproject.toml data-analysis/README.md /app/data-analysis/
COPY data-analysis/sportatlas /app/data-analysis/sportatlas
COPY data-analysis/config /app/data-analysis/config
COPY app/backend/pyproject.toml /app/backend/
COPY app/backend/sportatlas_app /app/backend/sportatlas_app
RUN pip install "/app/data-analysis[geo]" /app/backend \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /data && chown app:app /data
COPY --from=web /web/dist /app/static
USER app
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/api/status' % os.environ.get('PORT','8080'), timeout=4)" || exit 1
CMD ["sportatlas-app", "serve"]
