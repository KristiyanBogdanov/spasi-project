/** Screenshots of the main screens for docs/screenshots (run against the stack named by E2E_BASE_URL). */
import { test } from "@playwright/test";
import path from "node:path";
import { world } from "./helpers";

const OUT = process.env.SCREENSHOT_DIR ?? path.resolve(import.meta.dirname, "..", "..", "docs", "screenshots");

test("capture the main screens", async ({ page, request }) => {
  test.setTimeout(180_000);
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[0].id;
  const ids = w.municipalities.slice(0, 3).map((m) => m.code).join(",");
  const [a, b] = [w.snaps[Math.max(0, w.snaps.length - 8)], w.latest];
  const shots: [string, string][] = [
    ["01-overview", "/"],
    ["02-atlas-municipalities", "/atlas?level=municipality"],
    ["03-atlas-region-panel", `/atlas?region=${w.districts[0].code}`],
    ["04-atlas-change", `/atlas?mode=change&a=${a}&b=${b}&level=municipality`],
    ["05-history-series", `/history?dim=region&level=district&series=${w.districts.slice(0, 3).map((d) => d.code).join(",")}`],
    ["06-history-transitions", `/history?tab=transitions&a=${a}&b=${b}`],
    ["07-history-events", "/history?tab=events&type=deletions"],
    ["08-compare", `/compare?kind=municipality&ids=${ids}&context=true`],
    ["09-sports", "/sports"],
    ["10-sport-profile", `/sports/${sport}`],
    ["11-methodology", "/methodology"],
    ["12-clubs", "/clubs"],
  ];
  for (const [name, url] of shots) {
    await page.goto(url);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
  }
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/atlas?level=municipality");
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, "13-atlas-360px.png"), fullPage: true });
});
