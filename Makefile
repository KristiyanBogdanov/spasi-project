# SportAtlas BG - developer commands. `make help` lists them.
SHELL := /bin/bash
PY := backend/.venv/bin/python
APY := data-analysis/.venv/bin/python
COMPOSE := docker compose
TEST_COMPOSE := docker compose -p sportatlas-test -f compose.test.yaml

.PHONY: help venv up down logs test test-analysis test-backend test-frontend e2e lint privacy-check openapi bench verify-baseline

help:
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

venv: ## create backend/.venv with the ETL and dev dependencies
	python3 -m venv backend/.venv
	backend/.venv/bin/pip install -q --upgrade pip
	backend/.venv/bin/pip install -q -e "data-analysis[geo,dev]" -e "backend[etl,dev]"

up: ## build and start the application (first start downloads and loads the data)
	SPORTATLAS_UID=$$(id -u) SPORTATLAS_GID=$$(id -g) GIT_COMMIT=$$(git rev-parse --short HEAD 2>/dev/null || echo unknown) $(COMPOSE) up --build -d
	@echo "SportAtlas BG: http://localhost:$${WEB_PORT:-8080}  (progress: make logs)"

down: ## stop the application (data and database volume are kept)
	$(COMPOSE) down

logs: ## follow the bootstrap and API logs
	$(COMPOSE) logs -f bootstrap api

test: test-analysis test-backend test-frontend ## everything except E2E

test-analysis: ## regression tests of the analysis package
	cd data-analysis && .venv/bin/python -m pytest

test-backend: ## backend unit, ETL, API and privacy tests (starts a throwaway PostgreSQL)
	cd backend && .venv/bin/python -m pytest

test-frontend: ## frontend unit and component tests
	cd frontend && npm run test -- --run

e2e: ## Playwright end-to-end tests against the fixture stack
	./e2e/run.sh

lint: ## ruff, mypy, eslint, prettier, tsc
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy sportatlas_app
	cd frontend && npm run lint && npm run typecheck && npm run format:check

privacy-check: ## personal-data checks (run before every commit)
	$(PY) -m sportatlas_app.etl.privacy_check

openapi: ## regenerate backend/openapi.json and the typed frontend client
	cd backend && .venv/bin/python -m sportatlas_app.api.export_openapi openapi.json
	cd frontend && npm run openapi

bench: ## p50/p95 of the main API routes with 10 concurrent readers
	$(PY) backend/scripts/bench.py

verify-baseline: ## control values of the analysis on the pinned baseline resources
	$(COMPOSE) run --rm etl sportatlas-etl verify-baseline
