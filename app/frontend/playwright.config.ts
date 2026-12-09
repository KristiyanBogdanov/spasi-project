import { defineConfig, devices } from '@playwright/test';

// E2E against the synthetic fixture stack: backend + built frontend on port 18090 (no portal access).
const PORT = 18090;
export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: { baseURL: `http://127.0.0.1:${PORT}`, locale: 'bg-BG', timezoneId: 'Europe/Sofia', acceptDownloads: true },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } } },
  ],
  webServer: {
    command:
      `../backend/.venv/bin/python ../backend/scripts/make_fixture_db.py ../../data-e2e && ` +
      `SPORTATLAS_DATA_DIR=../../data-e2e SYNC_ENABLED=false PORT=${PORT} SPORTATLAS_STATIC_DIR=dist ../backend/.venv/bin/sportatlas-app serve`,
    url: `http://127.0.0.1:${PORT}/api/status`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
