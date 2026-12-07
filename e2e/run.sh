#!/bin/bash
# Full E2E run on a clean fixture stack (synthetic data, own volume and data directory).
#   ./e2e/run.sh            build, start from an empty state, test, tear down
#   KEEP=1 ./e2e/run.sh     leave the stack running at http://127.0.0.1:8081
set -euo pipefail
cd "$(dirname "$0")/.."
export SPORTATLAS_UID=$(id -u) SPORTATLAS_GID=$(id -g)
export SPORTATLAS_TEST_DATA_DIR="${SPORTATLAS_TEST_DATA_DIR:-$PWD/.e2e-data}"
export TEST_WEB_PORT="${TEST_WEB_PORT:-8081}"
tc() { docker compose -p sportatlas-test -f compose.test.yaml "$@"; }

tc down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf "$SPORTATLAS_TEST_DATA_DIR"; mkdir -p "$SPORTATLAS_TEST_DATA_DIR"
tc up --build -d
echo "waiting for the fixture stack..."
for i in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:${TEST_WEB_PORT}/api/v1/readyz" >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS "http://127.0.0.1:${TEST_WEB_PORT}/api/v1/readyz" >/dev/null
cd e2e
[ -d node_modules ] || npm ci
status=0
E2E_FIXTURE=1 E2E_BASE_URL="http://127.0.0.1:${TEST_WEB_PORT}" npx playwright test --project=main --project=mobile --project=tablet --project=revision "$@" || status=$?
cd ..
if [ "${KEEP:-0}" != "1" ]; then
  tc down -v >/dev/null 2>&1 || true
  rm -rf "$SPORTATLAS_TEST_DATA_DIR"
fi
exit $status
