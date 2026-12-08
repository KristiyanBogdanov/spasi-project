/** AC-08, AC-09, AC-10, AC-15: the interface shows exactly what the API returns. */
import { expect, test } from "@playwright/test";
import { api, kpi, label, num, ready, rowValue, world } from "./helpers";

test("main path: overview → atlas → history → compare → sports profile → methodology", async ({ page, request }) => {
  const w = await world(request);
  const ov = await api(request, "/overview");
  await page.goto("/");
  await ready(page, "kpis");
  const k = ov.data.kpis;
  expect(await kpi(page, "kpi-registrations")).toBe(k.registrations);
  expect(await kpi(page, "kpi-entities")).toBe(k.entities);
  expect(await kpi(page, "kpi-sports")).toBe(k.diversity);
  expect(await kpi(page, "kpi-federations")).toBe(k.federations);
  expect(await kpi(page, "kpi-municipalities-with")).toBe(k.reach_municipalities);
  expect(await kpi(page, "kpi-municipalities-without")).toBe(k.municipalities_without);
  await expect(page.getByTestId("kpi-municipalities-with")).toContainText(String(k.municipalities_total));
  await expect(page.getByTestId("snapshot-select")).toHaveValue(label(w.latest)); // the real label is shown at once
  await expect(page.getByTestId("footer-version")).toContainText(label(w.latest));
  await expect(page.getByText("Неофициално приложение – не е официален регистър.")).toBeVisible();
  // top lists: the table twin holds the API values
  const top = page.getByTestId("top-sports");
  await top.getByTestId("view-switch").getByText("Таблица").click();
  for (const row of ov.data.top_sports.slice(0, 3)) {
    expect(num(await rowValue(top, row.id, "registrations"))).toBe(row.registrations);
  }
  await expect(page.getByTestId("national-history").getByTestId("echart")).toBeVisible();

  await page.getByRole("link", { name: "Атлас", exact: true }).click();
  await ready(page, "atlas-table");
  await expect(page).toHaveURL(/\/atlas$/);
  await page.getByRole("link", { name: "История", exact: true }).click();
  await ready(page, "history-frame");
  await page.getByRole("link", { name: "Сравнения", exact: true }).click();
  await expect(page.getByTestId("need-two")).toBeVisible();
  await page.getByRole("link", { name: "Спортове и федерации", exact: true }).click();
  await ready(page, "category-table");
  const sports = await api(request, "/sports");
  const first = sports.data[0];
  expect(num(await rowValue(page.getByTestId("category-table"), first.id, "registrations"))).toBe(first.registrations);
  await page.getByTestId("category-table").getByRole("link", { name: first.name, exact: true }).click();
  await ready(page, "profile-kpis");
  await expect(page).toHaveURL(new RegExp(`/sports/${first.id}`));
  const prof = await api(request, `/sports/${first.id}`);
  expect(await kpi(page, "kpi-registrations")).toBe(prof.data.kpis.registrations);
  expect(await kpi(page, "kpi-municipalities")).toBe(prof.data.kpis.reach_municipalities);
  await expect(page.getByText("не удостоверяват, че организацията е активна")).toBeVisible();
  await page.getByRole("link", { name: "Данни и методология", exact: true }).first().click();
  await ready(page, "page-methodology");
  await expect(page.getByTestId("source-facts")).toContainText(ov.source.publisher);
  await expect(page.getByTestId("status-scheduler")).toContainText("изключена"); // the disabled scheduler is shown honestly
  await expect(page.getByTestId("coverage-calendar")).toBeVisible();
});

test("selecting another version updates the numbers and marks the point without cutting the history", async ({ page, request }) => {
  const w = await world(request);
  const other = w.snaps[1];
  const ov = await api(request, "/overview", { snapshot: other });
  await page.goto("/");
  await ready(page, "kpis");
  await page.getByTestId("snapshot-select").click();
  await page.getByRole("option", { name: label(other), exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`snapshot=${other}`));
  await expect.poll(async () => kpi(page, "kpi-registrations")).toBe(ov.data.kpis.registrations);
  const frame = page.getByTestId("national-history");
  await frame.getByTestId("view-switch").getByText("Таблица").click();
  await expect(frame.locator("tbody tr")).toHaveCount(w.snaps.length); // every version is still there
});

test("atlas: map, table and totals agree; zero and unknown are separate (AC-08)", async ({ page, request }) => {
  const w = await world(request);
  for (const level of ["district", "municipality"] as const) {
    const data = await api(request, "/regions", { level });
    const geo = await api(request, `/geometry/${level}`);
    await page.goto(`/atlas?level=${level}`);
    await ready(page, "atlas-table");
    const table = page.getByTestId("atlas-table");
    await expect(table.locator("tbody tr")).toHaveCount(data.data.length);
    await expect(page.locator("[data-testid=choropleth-map] path.leaflet-interactive")).toHaveCount(geo.features.length);
    for (const row of [data.data[0], data.data[Math.floor(data.data.length / 2)], data.data[data.data.length - 1]]) {
      expect(num(await rowValue(table, row.code, "value"))).toBe(row.value);
    }
    expect(num(await page.getByTestId("total-value").textContent())).toBe(data.totals.value);
    expect(num(await page.getByTestId("unknown-value").textContent())).toBe(data.unknown_geography_records);
    const sum = data.data.reduce((s: number, r: any) => s + r.value, 0) + data.unknown_geography_records;
    expect(sum).toBe(data.totals.registrations); // territories + unknown = total
    const zero = data.data.find((r: any) => r.value === 0);
    if (zero) {
      const expected = data.unknown_geography_records > 0 ? "установени вписвания" : "няма вписване";
      expect(await rowValue(table, zero.code, "value")).toContain(expected);
      await expect(page.getByTestId("map-legend")).toContainText(expected);
    }
    await expect(page.getByTestId("map-legend").locator("[data-legend-class]").first()).toBeVisible();
    // real geography carries the NSI attribution and the projection note; fixture geography is never presented as a real map
    await expect(page.getByTestId("atlas-frame")).toContainText(
      w.fixture ? "Синтетична география за демонстрация – не е реална карта." : "Граници: НСИ, версия 2024.1 (към 31.12.2024). Историческите данни са показани върху тези граници.",
    );
    await expect(page.getByTestId("atlas-frame").getByTestId("chart-unit")).toContainText("брой вписвания");
    // the CSV of the same request carries the same numbers
    const csv = await request.get(`/api/v1/export/regions.csv?level=${level}`);
    const lines = (await csv.text()).replace(/^﻿/, "").trim().split("\r\n");
    expect(lines.length - 1).toBe(data.data.length + 1);
    expect(csv.headers()["content-disposition"]).toContain(`sportatlas_regions_${w.latest}_${w.revision}.csv`);
  }
});

test("atlas filters, metric, region panel, drill-down and back keep their state (AC-08)", async ({ page, request }) => {
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[0].id;
  const snap = w.snaps[w.snaps.length - 2];
  const data = await api(request, "/regions", { level: "district", metric: "entities", sport, snapshot: snap });
  await page.goto(`/atlas?metric=entities&sport=${sport}&snapshot=${snap}`);
  await ready(page, "atlas-table");
  const table = page.getByTestId("atlas-table");
  const target = data.data[0];
  expect(num(await rowValue(table, target.code, "value"))).toBe(target.value);
  await expect(page.getByTestId("atlas-frame").getByTestId("chart-scope")).toContainText(label(snap));
  // select the region from the table (keyboard-accessible alternative to clicking the map)
  await table.locator(`tr[data-row="${target.code}"] button`).click();
  await expect(page).toHaveURL(new RegExp(`region=${target.code}`));
  const profile = await api(request, `/regions/district/${target.code}`, { sport, snapshot: snap });
  await expect(page.getByTestId("region-panel-name")).toHaveText(target.name);
  expect(num(await page.getByTestId("panel-registrations").textContent())).toBe(profile.data.kpis.registrations);
  expect(num(await page.getByTestId("panel-entities").textContent())).toBe(profile.data.kpis.entities);
  // links from the panel carry the filters
  await expect(page.getByTestId("panel-add-compare")).toHaveAttribute("href", new RegExp(`snapshot=${snap}.*sport=${sport}.*kind=district&ids=${target.code}`));
  // drill-down to the municipalities of the district
  await page.getByTestId("panel-drill").click();
  await expect(page).toHaveURL(new RegExp(`level=municipality.*district=${target.code}`));
  const children = await api(request, "/regions", { level: "municipality", metric: "entities", sport, snapshot: snap, district: target.code });
  await expect(table.locator("tbody tr")).toHaveCount(children.data.length);
  await expect(page.getByTestId("drill-scope")).toContainText(target.name);
  expect(num(await page.getByTestId("total-value").textContent())).toBe(children.totals.value);
  await expect(page.locator("[data-testid=choropleth-map] path.leaflet-interactive")).toHaveCount(children.data.length);
  // back restores the previous view with all filters
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`metric=entities.*sport=${sport}.*region=${target.code}`));
  await expect(table.locator("tbody tr")).toHaveCount(data.data.length);
  await expect(page.getByTestId("region-panel-name")).toHaveText(target.name);
  await page.reload();
  await ready(page, "atlas-table");
  await expect(page.getByTestId("region-panel-name")).toHaveText(target.name); // refresh keeps the view
  await page.getByTestId("clear-filters").click();
  await expect(page).toHaveURL(/\/atlas$/);
});

test("atlas change mode shows B − A with a diverging legend and both dates (FR-A04, AC-07)", async ({ page, request }) => {
  const w = await world(request);
  const [a, b] = [w.snaps[0], w.latest];
  const data = await api(request, "/regions", { level: "municipality", snapshot: a, b });
  await page.goto(`/atlas?mode=change&a=${a}&b=${b}&level=municipality`);
  await ready(page, "atlas-table");
  const table = page.getByTestId("atlas-table");
  await expect(page.getByTestId("atlas-frame").getByTestId("chart-scope")).toContainText(`${label(a)} → ${label(b)}`);
  expect(num(await page.getByTestId("total-delta").textContent())).toBe(data.totals.delta);
  for (const row of data.data.slice(0, 3)) {
    expect(num(await rowValue(table, row.code, "a"))).toBe(row.a);
    expect(num(await rowValue(table, row.code, "b"))).toBe(row.b);
    expect(num(await rowValue(table, row.code, "delta"))).toBe(row.delta);
  }
  const fromZero = data.data.find((r: any) => r.a === 0 && r.b > 0);
  if (fromZero) expect(await rowValue(table, fromZero.code, "delta_pct")).toBe("неприложимо"); // never ∞ or 100 %
  await expect(page.getByTestId("map-legend")).toContainText("0");
  await expect(page.getByTestId("map-legend")).toContainText("Разлика (B − A)");
  await expect(page.getByTestId("warnings")).toContainText("референтните граници");
});

test("history: up to five series of one dimension, table and unit match the API (AC-09)", async ({ page, request }) => {
  const w = await world(request);
  const codes = w.districts.slice(0, 2).map((d) => d.code).sort();
  const data = await api(request, "/history", { metric: "entities", dim: "region", level: "district", series: codes.join(",") });
  await page.goto(`/history?metric=entities&dim=region&level=district&series=${codes.join(",")}`);
  await ready(page, "history-frame");
  const frame = page.getByTestId("history-frame");
  await expect(frame.getByTestId("chart-unit")).toContainText("юридически лица");
  await frame.getByTestId("view-switch").getByText("Таблица").click();
  const table = page.getByTestId("history-table");
  await expect(table.locator("tbody tr")).toHaveCount(data.data.series[0].points.length);
  for (const [i, s] of data.data.series.entries()) {
    await expect(table.getByRole("columnheader", { name: s.name })).toBeVisible();
    const last = s.points[s.points.length - 1];
    expect(num(await rowValue(table, last.period, `s${i}`))).toBe(last.value);
  }
  if (data.data.gap_intervals.length) await expect(page.getByTestId("warnings")).toContainText("Линията е прекъсната");
  // yearly view: a year without a version is "no data", never zero
  await page.getByTestId("granularity-switch").getByText("по години").click();
  await expect(page).toHaveURL(/granularity=year/);
  const yearly = await api(request, "/history", { metric: "entities", dim: "region", level: "district", series: codes.join(","), granularity: "year" });
  const empty = yearly.data.series[0].points.find((p: any) => p.value === null);
  if (empty) expect(await rowValue(table, empty.period, "s0")).toBe("няма данни");
  // a sixth series in the URL is refused with a visible notice
  const six = w.municipalities.slice(0, 6).map((m) => m.code).join(",");
  await page.goto(`/history?dim=region&level=municipality&series=${six}`);
  await expect(page.getByTestId("invalid-params")).toContainText("series");
});

test("history: transitions between two versions and registry events (FR-H04..H06)", async ({ page, request }) => {
  const w = await world(request);
  const [a, b] = [w.snaps[0], w.latest];
  const tr = (await api(request, "/transitions", { a, b })).data;
  await page.goto(`/history?tab=transitions&a=${a}&b=${b}`);
  await ready(page, "transition-kpis");
  expect(await kpi(page, "tr-appeared")).toBe(tr.appeared);
  expect(Math.abs(await kpi(page, "tr-disappeared"))).toBe(tr.disappeared);
  expect(await kpi(page, "tr-changed")).toBe(tr.changed);
  expect(await kpi(page, "tr-net")).toBe(tr.net_change);
  expect(await kpi(page, "tr-unresolved")).toBe(tr.unresolved_a + tr.unresolved_b);
  await expect(page.getByTestId("transition-balance")).toContainText("Балансът е изпълнен");
  await expect(page.getByText("наблюдавани разлики между публикувани версии, а не дати на административни събития")).toBeVisible();
  if (tr.gap) await expect(page.getByTestId("transition-gap")).toBeVisible();
  const cons = (await api(request, "/transitions/consecutive")).data;
  const frame = page.getByTestId("consecutive-frame");
  await frame.getByTestId("view-switch").getByText("Таблица").click();
  await expect(page.getByTestId("consecutive-table").locator("tbody tr")).toHaveCount(cons.length);

  await page.getByTestId("tab-events").click();
  await page.getByTestId("event-type").getByText("Заличавания").click();
  await ready(page, "deletion-totals");
  const del = (await api(request, "/events", { type: "deletions" })).data;
  expect(await kpi(page, "del-all")).toBe(del.totals.all_unique);
  expect(await kpi(page, "del-latest")).toBe(del.totals.in_latest_list);
  expect(await kpi(page, "del-reliable")).toBe(del.totals.reliable_date);
  await expect(page.getByTestId("no-geo-note")).toBeVisible();
  await expect(page.getByTestId("region-select")).toHaveCount(0); // no geographic filter for deletions
  await expect(page.getByTestId("by-reason")).toBeVisible();
  const text = (await page.getByTestId("page-history").innerText()).toLowerCase();
  for (const banned of ["закрити клубове", "процент на заличаване", "новосъздадени"]) expect(text).not.toContain(banned);
});

test("compare: 2–5 objects, a sixth is refused, context rows are separate (AC-09)", async ({ page, request }) => {
  const w = await world(request);
  const five = w.municipalities.slice(0, 5).map((m) => m.code).sort();
  const data = await api(request, "/compare", { kind: "municipality", ids: five.join(","), context: "true" });
  await page.goto(`/compare?kind=municipality&ids=${five.join(",")}&context=true`);
  await ready(page, "compare-frame");
  const table = page.getByTestId("compare-table-inline");
  await expect(table.locator("tbody tr")).toHaveCount(data.data.length);
  for (const row of data.data.filter((r: any) => r.role === "target")) {
    expect(num(await rowValue(table, `target:municipality:${row.id}`, "registrations"))).toBe(row.values.registrations);
  }
  const country = data.data.find((r: any) => r.kind === "country");
  expect(num(await rowValue(table, "context:country:", "registrations"))).toBe(country.values.registrations);
  await expect(table.locator('tr[data-row="context:country:"]')).toContainText("контекст");
  await expect(page.getByTestId("compare-context")).toContainText("целият регистър");
  // the sixth object is refused with a message and nothing changes
  const sixth = w.municipalities[5];
  await page.getByTestId("objects-select").click();
  await page.getByTestId("objects-select").fill(sixth.name);
  await page.getByRole("option", { name: new RegExp(`^${sixth.name}`) }).first().click();
  await expect(page.getByTestId("limit-message")).toContainText("най-много пет");
  await expect(table.locator("tbody tr")).toHaveCount(data.data.length);
  expect(new URL(page.url()).searchParams.get("ids")).toBe(five.join(","));
  // two versions: A, B, difference and "not applicable" for 0 → N
  const pair = five.slice(0, 2).join(",");
  const [a, b] = [w.snaps[0], w.latest];
  const ch = await api(request, "/compare", { kind: "municipality", ids: pair, a, b });
  await page.goto(`/compare?kind=municipality&ids=${pair}&mode=change&a=${a}&b=${b}`);
  await ready(page, "compare-frame");
  for (const row of ch.data) {
    const key = `target:municipality:${row.id}`;
    expect(num(await rowValue(page.getByTestId("compare-table-inline"), key, "delta"))).toBe(row.changes.registrations.delta);
    if (row.changes.registrations.delta_pct === null) expect(await rowValue(page.getByTestId("compare-table-inline"), key, "delta_pct")).toBe("неприложимо");
  }
  await expect(page.getByTestId("compare-frame").getByTestId("chart-scope")).toContainText(`${label(a)}`);
});

test("copied link names the revision and the version and restores the view in a fresh browser (AC-10)", async ({ page, request, browser }) => {
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[1].id;
  await page.goto(`/atlas?level=municipality&sport=${sport}&view=table`);
  await ready(page, "atlas-table");
  const total = num(await page.getByTestId("total-value").textContent());
  const shareUrl = await page.getByTestId("copy-link").getAttribute("data-share-url");
  expect(shareUrl).toContain(`revision=${w.revision}`);
  expect(shareUrl).toContain(`snapshot=${w.latest}`); // an explicit version, never "latest"
  expect(shareUrl).toContain(`sport=${sport}`);
  expect(shareUrl).not.toMatch(/q=|name=/);
  const context = await browser.newContext({ locale: "bg-BG" }); // no storage shared with the first one
  const fresh = await context.newPage();
  await fresh.goto(shareUrl!);
  await ready(fresh, "atlas-table");
  expect(num(await fresh.getByTestId("total-value").textContent())).toBe(total);
  expect(await fresh.evaluate(() => window.localStorage.length + window.sessionStorage.length)).toBe(0);
  expect(await fresh.evaluate(() => document.cookie)).toBe("");
  await context.close();
});

test("sports and federations: lists, profile of a federation, links carry the version", async ({ page, request }) => {
  const w = await world(request);
  const snap = w.snaps[w.snaps.length - 2];
  const feds = await api(request, "/federations", { snapshot: snap });
  await page.goto(`/federations?snapshot=${snap}`);
  await ready(page, "category-table");
  await expect(page.getByTestId("category-table").locator("tbody tr")).toHaveCount(feds.data.length);
  const fed = feds.data[0];
  await page.getByTestId("category-table").locator(`tr[data-row="${fed.id}"] td[data-col="name"] a`).click();
  await ready(page, "profile-kpis");
  await expect(page).toHaveURL(new RegExp(`/federations/${fed.id}\\?snapshot=${snap}`));
  const prof = await api(request, `/federations/${fed.id}`, { snapshot: snap });
  expect(await kpi(page, "kpi-registrations")).toBe(prof.data.kpis.registrations);
  await expect(page.getByTestId("federation-sport")).toContainText(prof.data.sport.name);
  await expect(page.getByTestId("name-history")).toBeVisible();
  await expect(page.getByTestId("to-atlas")).toHaveAttribute("href", new RegExp(`snapshot=${snap}.*federation=${fed.id}`));
  await page.getByTestId("to-history").click();
  await ready(page, "history-frame");
  await expect(page).toHaveURL(new RegExp(`dim=federation.*series=${fed.id}`));
});
