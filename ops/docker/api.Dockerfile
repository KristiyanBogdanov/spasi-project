# API image: read-only FastAPI service. No pandas/geopandas, no data, no access to the data directory.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp

WORKDIR /app
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/sportatlas_app backend/sportatlas_app
RUN pip install ./backend && rm -rf backend \
    && python -c "import sportatlas_app.api.main" \
    && ! python -c "import pandas" 2>/dev/null

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=6 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/healthz', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "sportatlas_app.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--workers", "2"]
