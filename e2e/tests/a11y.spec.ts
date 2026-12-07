/** NF-02: automated axe check on every main page and the keyboard scenario. */
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { ready, world } from "./helpers";

const PAGES: [string, string, string][] = [
  ["overview", "/", "kpis"],
  ["atlas", "/atlas?level=municipality", "atlas-table"],
  ["atlas change", "/atlas?mode=change", "atlas-table"],
  ["history series", "/history", "history-frame"],
  ["history transitions", "/history?tab=transitions", "transition-kpis"],
  ["history events", "/history?tab=events&type=deletions", "deletion-totals"],
  ["compare", "/compare", "need-two"],
  ["sports", "/sports", "category-table"],
  ["federations", "/federations", "category-table"],
  ["methodology", "/methodology", "sync-status"],
];

for (const [name, path, marker] of PAGES) {
  test(`axe: ${name}`, async ({ page }) => {
    await page.goto(path);
    await ready(page, marker);
    await page.waitForTimeout(400);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(serious.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target}`)).toEqual([]);
  });
}

test("axe: profile and comparison with data", async ({ page, request }) => {
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[0].id;
  const ids = w.municipalities.slice(0, 2).map((m) => m.code).join(",");
  for (const [path, marker] of [[`/sports/${sport}`, "profile-kpis"], [`/compare?kind=municipality&ids=${ids}&context=true`, "compare-frame"], [`/atlas?region=${w.districts[0].code}`, "region-panel-name"]]) {
    await page.goto(path);
    await ready(page, marker);
    await page.waitForTimeout(400);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(results.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${path} ${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
  }
});

test("keyboard: skip link, visible focus, region selection without the mouse", async ({ page, request }) => {
  const w = await world(request);
  await page.goto("/atlas");
  await ready(page, "atlas-table");
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Към съдържанието" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport(); // the skip link becomes visible on focus
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  // the shapes of the map are not in the tab order (documented decision); the table is the keyboard path
  expect(await page.locator("[data-testid=choropleth-map] [tabindex]").count()).toBe(0);
  const first = page.getByTestId("atlas-table").locator("tbody tr button").first();
  await first.focus();
  const outline = await first.evaluate((el) => getComputedStyle(el).outlineStyle + " " + getComputedStyle(el).outlineWidth);
  expect(outline).not.toContain("none");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("region-panel-name")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("region")).toBeTruthy();
  // sorting by keyboard
  const sort = page.getByTestId("atlas-table").getByRole("button", { name: /Вписвания/ });
  await sort.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("atlas-table").getByRole("columnheader", { name: /Вписвания/ })).toHaveAttribute("aria-sort", /ascending|descending/);
  // the scroll container of the table is reachable and labelled
  await expect(page.getByRole("region", { name: /Всички области/ })).toHaveAttribute("tabindex", "0");
  // tabs are operable with arrow keys
  await page.goto("/history");
  await ready(page, "history-frame");
  await page.getByTestId("tab-series").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/tab=transitions/);
  expect(w.districts.length).toBeGreaterThan(0);
});
