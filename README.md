# SportAtlas BG

Уеб платформа за регистъра на спортните клубове (data.egov.bg). Работна версия — пълните инструкции се допълват в последния етап.

## Development (English)

```bash
# backend
python3.13 -m venv app/backend/.venv
app/backend/.venv/bin/pip install -e "data-analysis[geo,dev]" -e "app/backend[dev]"
app/backend/.venv/bin/python -m pytest app/backend/tests

# frontend
cd app/frontend && npm ci && npm test && npm run build

# synthetic fixture stack (no portal access), http://localhost:18080
app/backend/.venv/bin/python app/backend/scripts/make_fixture_db.py data-fixture
docker compose -f docker-compose.yml -f docker-compose.fixture.yml up --build
```

The analysis package and its report live in `data-analysis/`.
