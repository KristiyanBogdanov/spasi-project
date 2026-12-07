/**
 * AC-10 and scenario 4 of the SRS, on the FIXTURE stack only: a new valid version is published, an old
 * shared link keeps its numbers, and a malformed resource never replaces the published state.
 */
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { api, kpi, label, num, ready, world } from "./helpers";

const ROOT = path.resolve(import.meta.dirname, "..", "..");

function sync(scenario: string): number {
  try {
    execFileSync("docker", ["compose", "-p", "sportatlas-test", "-f", "compose.test.yaml", "run", "--rm", "-e", `FIXTURE_SCENARIO=${scenario}`, "etl", "sportatlas-etl", "sync"], { cwd: ROOT, stdio: "pipe", env: process.env });
    return 0;
  } catch (err) {
    return (err as { status?: number }).status ?? 1;
  }
}

test.describe.configure({ mode: "serial" });

test("a shared link keeps its numbers after a newer publication; the banner offers the new revision", async ({ page, request, browser }) => {
  const before = await world(request);
  expect(before.fixture).toBe(true);
  await page.goto("/atlas?level=municipality&view=table");
  await ready(page, "atlas-table");
  const total = num(await page.getByTestId("total-value").textContent());
  const shareUrl = (await page.getByTestId("copy-link").getAttribute("data-share-url"))!;

  expect(sync("new_snapshot")).toBe(0); // a new valid version arrives and is published
  const after = await world(request);
  expect(after.revision).not.toBe(before.revision);
  expect(after.snaps.length).toBe(before.snaps.length + 1);

  const context = await browser.newContext({ locale: "bg-BG" });
  const fresh = await context.newPage();
  await fresh.goto("/");
  await ready(fresh, "kpis");
  await expect(fresh.getByTestId("snapshot-select")).toHaveValue(label(after.latest)); // ordinary browsing shows the newest data
  const current = await api(request, "/overview");
  expect(await kpi(fresh, "kpi-registrations")).toBe(current.data.kpis.registrations);

  await fresh.goto(shareUrl); // the old link: same revision, same filters, same numbers
  await ready(fresh, "atlas-table");
  expect(num(await fresh.getByTestId("total-value").textContent())).toBe(total);
  await expect(fresh.getByTestId("footer-version")).toContainText(before.revision);
  await expect(fresh.getByTestId("revision-banner")).toContainText("Налична е по-нова");
  await fresh.getByTestId("to-current-revision").click();
  await ready(fresh, "atlas-table");
  expect(fresh.url()).not.toContain("revision=");
  await expect(fresh.getByTestId("footer-version")).toContainText(after.revision);
  await context.close();
});

test("a repeated sync publishes nothing and the status tells the two moments apart", async ({ page, request }) => {
  const before = await api(request, "/status");
  expect(sync("new_snapshot")).toBe(0);
  const after = await api(request, "/status");
  expect(after.current_revision).toBe(before.current_revision);
  expect(after.last_successful_publish_at).toBe(before.last_successful_publish_at); // no fake freshness
  expect(after.last_checked_at >= before.last_checked_at).toBe(true);
  expect(after.runs[0].status).toBe("no_change");
  await page.goto("/methodology#status");
  await ready(page, "sync-status");
  await expect(page.getByTestId("runs-table").locator("tbody tr").first()).toContainText("проверено – няма нови данни");
});

test("a malformed resource never replaces the published data; the status is degraded and sanitized", async ({ page, request }) => {
  const before = await api(request, "/overview");
  expect(sync("new_snapshot,truncated_resource")).toBe(2);
  const after = await api(request, "/overview");
  expect(after.snapshot.label).toBe(before.snapshot.label);
  expect(after.data.kpis).toEqual(before.data.kpis); // last valid numbers stay
  const status = await api(request, "/status");
  expect(status.status).toBe("degraded");
  expect(status.problem_resources.map((r: any) => r.reason_code)).toContain("unparseable_csv");
  expect(JSON.stringify(status)).not.toContain("СК Синтетичен");
  await page.goto("/methodology#status");
  await ready(page, "sync-status");
  await expect(page.getByTestId("status-overall")).toHaveAttribute("data-status", "degraded");
  await expect(page.getByTestId("sync-status")).toContainText("файлът не може да се прочете");
  await expect(page.getByTestId("excluded-resources")).toContainText("в карантина");
  await page.goto("/");
  await ready(page, "kpis");
  expect(await kpi(page, "kpi-registrations")).toBe(before.data.kpis.registrations);
});
