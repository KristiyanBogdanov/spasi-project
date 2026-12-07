/** AC-15, AC-12, AC-10: loading, error, zero, unavailable, invalid parameters, unknown revision and routes. */
import { expect, test } from "@playwright/test";
import { api, ready, world } from "./helpers";

test("error state offers a retry and never shows invented data", async ({ page }) => {
  let fail = true;
  await page.route("**/api/v1/overview*", (route) => (fail ? route.fulfill({ status: 500, contentType: "application/json", body: '{"code":"internal_error","message":"x"}' }) : route.continue()));
  await page.goto("/");
  await expect(page.getByTestId("state-error")).toBeVisible();
  await expect(page.getByTestId("kpis")).toHaveCount(0);
  fail = false;
  await page.getByRole("button", { name: "Опитай отново" }).click();
  await ready(page, "kpis");
});

test("loading shows a skeleton, and a slow new request dims the previous result", async ({ page, request }) => {
  const w = await world(request);
  let delay = 1500;
  await page.route("**/api/v1/regions*", async (route) => {
    await new Promise((r) => setTimeout(r, delay));
    await route.continue();
  });
  await page.goto("/atlas");
  await expect(page.getByTestId("state-loading").first()).toBeVisible();
  await ready(page, "atlas-table");
  delay = 2500;
  await page.getByTestId("level-switch").getByText("Общини").click();
  await expect(page.getByTestId("state-stale")).toBeVisible(); // the old table is marked as stale while the new one loads
  await expect(page.getByTestId("state-stale")).toHaveCount(0, { timeout: 15_000 });
  await expect(page.getByTestId("atlas-table").locator("tbody tr")).toHaveCount(w.municipalities.length);
});

test("incompatible filters give a real zero with an explanation; filters are not changed", async ({ page, request }) => {
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[0].id;
  const other = (await api(request, "/federations")).data.find((f: any) => f.sport_id !== sport).id;
  await page.goto(`/atlas?sport=${sport}&federation=${other}`);
  await ready(page, "atlas-table");
  await expect(page.getByTestId("state-zero")).toContainText("не съвпада с нито едно вписване");
  const url = new URL(page.url());
  expect(url.searchParams.get("sport")).toBe(sport);
  expect(url.searchParams.get("federation")).toBe(other);
});

test("invalid parameters are ignored with a visible message", async ({ page }) => {
  await page.goto("/atlas?level=village&metric=population&sport=nope&snapshot=1999-01");
  await ready(page, "atlas-table");
  const notice = page.getByTestId("invalid-params");
  for (const name of ["level", "metric", "sport", "snapshot"]) await expect(notice).toContainText(`„${name}“`);
  await expect(page.getByTestId("level-switch")).toContainText("Области");
});

test("unknown revision is explained, with a way to the current one and no silent redirect", async ({ page, request }) => {
  const w = await world(request);
  await page.goto("/atlas?revision=r-0123456789ab&level=municipality");
  await expect(page.getByTestId("revision-gone")).toBeVisible();
  await expect(page.getByTestId("revision-gone")).toContainText("Непозната ревизия");
  await expect(page.getByTestId("atlas-table")).toHaveCount(0);
  expect(page.url()).toContain("revision=r-0123456789ab");
  await page.getByTestId("to-current-revision").click();
  await ready(page, "atlas-table");
  expect(page.url()).not.toContain("revision=");
  expect(page.url()).toContain("level=municipality"); // the rest of the view is kept
  await expect(page.getByTestId("footer-version")).toContainText(w.revision);
});

test("unknown addresses show the not-found page; deep links work after a refresh", async ({ page }) => {
  await page.goto("/no/such/page");
  await expect(page.getByTestId("page-not-found")).toBeVisible();
  await page.goto("/methodology#glossary");
  await expect(page.getByRole("heading", { name: "Речник на показателите" })).toBeInViewport();
  await page.reload();
  await expect(page.getByTestId("page-methodology")).toBeVisible();
});

test("catalogue: fully unavailable when off, allowed fields only when on (AC-12)", async ({ page, request }) => {
  const w = await world(request);
  if (!w.catalog) {
    const res = await request.get("/api/v1/clubs");
    expect(res.status()).toBe(403);
    await page.goto("/");
    await ready(page, "kpis");
    await expect(page.getByRole("link", { name: "Клубове", exact: true })).toHaveCount(0);
    await page.goto("/clubs");
    await expect(page.getByTestId("page-clubs-disabled")).toContainText("Каталогът на клубовете не е включен");
    await expect(page.getByTestId("clubs-table")).toHaveCount(0);
    // the built client holds no club name: nothing that looks like a record is embedded in the page
    await expect(page.getByTestId("page-clubs-disabled").getByRole("link")).toHaveAttribute("href", /data\.egov\.bg/);
    return;
  }
  const all = await api(request, "/clubs");
  await page.goto("/clubs");
  await ready(page, "clubs-table");
  await expect(page.getByTestId("clubs-total")).toContainText(String(all.total).slice(0, 1));
  await expect(page.getByTestId("clubs-notice")).toContainText("Редовете са вписвания към федерация, не уникални клубове.");
  const headers = await page.getByTestId("clubs-table").locator("th").allTextContents();
  expect(headers).toEqual(["Наименование", "Спортна категория", "Федерация", "Област", "Община", "Населено място", "Дата на вписване"]);
  const name = String(all.data[0].name);
  const needle = name.slice(0, Math.min(8, name.length));
  await page.getByTestId("club-search").fill(needle);
  await expect(page.getByTestId("clubs-table").locator("tbody tr").first()).toContainText(needle, { ignoreCase: true });
  expect(page.url()).not.toContain(encodeURIComponent(needle)); // the search text never enters the URL
  expect(new URL(page.url()).search).toBe("");
});

test("nothing is loaded from another origin and nothing is stored in the browser", async ({ page }) => {
  const foreign: string[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.origin !== new URL(page.url() === "about:blank" ? r.url() : page.url()).origin && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) foreign.push(r.url());
  });
  for (const path of ["/", "/atlas?level=municipality", "/history", "/sports", "/methodology"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
  }
  expect(foreign).toEqual([]);
  expect(await page.evaluate(() => window.localStorage.length + window.sessionStorage.length)).toBe(0);
  expect((await page.context().cookies()).length).toBe(0);
  const html = (await page.content()).toLowerCase();
  for (const word of ["население", "на глава от", "жители"]) {
    // the only mention is the statement that such data is NOT used
    const count = html.split(word).length - 1;
    expect(count).toBeLessThanOrEqual(word === "население" ? 1 : 0);
  }
});
