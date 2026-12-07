import { defineConfig, devices } from "@playwright/test";

/**
 * E2E tests compare the interface with the API of the same stack, never with constants, so they run
 * both on the fixture stack (default, http://127.0.0.1:8081) and on the real local stack:
 *   E2E_BASE_URL=http://127.0.0.1:8080 npx playwright test --project=main --project=mobile
 */
const baseURL = process.env.E2E_BASE_URL ?? "http://127.0.0.1:8081";
const fixture = process.env.E2E_FIXTURE === "1";

export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  workers: 4,
  retries: 0,
  reporter: [["list"]],
  outputDir: "test-results",
  use: { baseURL, locale: "bg-BG", timezoneId: "Europe/Sofia", trace: "retain-on-failure", acceptDownloads: true },
  projects: [
    { name: "main", testIgnore: [/revision\.spec\.ts/, /screenshots\.spec\.ts/], use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } },
    { name: "mobile", testMatch: /layout\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 360, height: 740 } } },
    { name: "tablet", testMatch: /layout\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 768, height: 1024 } } },
    // changes the published data of the fixture stack, so it runs alone, after everything else
    ...(fixture ? [{ name: "revision", testMatch: /revision\.spec\.ts/, dependencies: ["main", "mobile", "tablet"], use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } }] : []),
    { name: "screenshots", testMatch: /screenshots\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } },
  ],
});
