/** NF-01: no horizontal page overflow at 360 and 768 px; wide tables scroll in their own container. */
import { expect, test } from "@playwright/test";
import { ready, world } from "./helpers";

const PAGES: [string, string][] = [
  ["/", "kpis"],
  ["/atlas?level=municipality", "atlas-frame"],
  ["/atlas?mode=change&view=table", "atlas-frame"],
  ["/history", "history-frame"],
  ["/history?tab=transitions", "transition-kpis"],
  ["/history?tab=events&type=deletions", "deletion-totals"],
  ["/sports", "category-table"],
  ["/methodology", "sync-status"],
];

test("pages fit the viewport without horizontal page scrolling", async ({ page, request }) => {
  const w = await world(request);
  const ids = w.municipalities.slice(0, 3).map((m) => m.code).join(",");
  const sport = w.sports.filter((s) => s.present)[0].id;
  const all: [string, string][] = [...PAGES, [`/compare?kind=municipality&ids=${ids}&context=true&mode=change`, "compare-frame"], [`/sports/${sport}`, "profile-kpis"]];
  for (const [path, marker] of all) {
    await page.goto(path);
    await ready(page, marker);
    await page.waitForTimeout(300);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(1);
  }
});

test("navigation and the atlas views work on a narrow screen", async ({ page }) => {
  const narrow = (page.viewportSize()?.width ?? 0) < 1000;
  await page.goto("/atlas");
  await ready(page, "atlas-frame");
  if (narrow) {
    await page.getByRole("button", { name: "Отвори менюто" }).click();
    await expect(page.getByRole("link", { name: "История", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Затвори менюто" }).click();
    // one of map / table is shown at a time; the switch is in the URL
    await expect(page.getByTestId("choropleth-map")).toBeVisible();
    await expect(page.getByTestId("atlas-table")).toBeHidden();
    await page.getByTestId("atlas-view-switch").getByText("Таблица").click();
    await expect(page).toHaveURL(/view=table/);
    await expect(page.getByTestId("atlas-table")).toBeVisible();
    await expect(page.getByTestId("choropleth-map")).toBeHidden();
  }
  // a wide table scrolls inside its own focusable region
  const region = page.getByRole("region", { name: /Всички области/ });
  if (await region.isVisible()) expect(await region.getAttribute("tabindex")).toBe("0");
});
