/** AC-11: CSV with the right rows and metadata; PNG and SVG are real files of their type with legend and source. */
import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { api, ready, world } from "./helpers";

async function download(page: import("@playwright/test").Page, frame: string, item: string) {
  const button = page.getByTestId(frame).getByTestId("export-menu");
  await button.click();
  // the dropdown that belongs to THIS button (several charts on a page have their own menu)
  const menu = page.locator(`[id="${await button.getAttribute("aria-controls")}"]`);
  const [file] = await Promise.all([page.waitForEvent("download"), menu.getByTestId(item).click()]);
  await page.keyboard.press("Escape");
  await menu.waitFor({ state: "hidden" }).catch(() => {});
  return { name: file.suggestedFilename(), body: await readFile((await file.path())!) };
}

test("chart export: CSV, SVG and PNG from the overview", async ({ page, request }) => {
  const w = await world(request);
  const ov = await api(request, "/overview");
  await page.goto("/");
  await ready(page, "kpis");
  const csv = await download(page, "top-sports", "export-csv");
  expect(csv.name).toBe(`sportatlas_overview_sports_${w.latest}_${w.revision}.csv`);
  expect(csv.body.subarray(0, 3)).toEqual(Buffer.from([0xef, 0xbb, 0xbf]));
  const lines = csv.body.toString("utf-8").replace(/^﻿/, "").trim().split("\r\n");
  expect(lines[0]).toBe("id,name,registrations,legal_entities,share_pct,snapshot_label,snapshot_precision,snapshot_b_label,unit,filters,dataset_revision,methodology_version,source,geo_reference");
  expect(lines.length - 1).toBe(ov.data.top_sports.length);
  expect(lines[1]).toContain(`${ov.data.top_sports[0].id},`);
  expect(lines[1]).toContain(`,${ov.data.top_sports[0].registrations},`);
  expect(lines[1]).toContain(w.revision);

  const svg = await download(page, "national-history", "export-svg");
  expect(svg.name).toMatch(/\.svg$/);
  const text = svg.body.toString("utf-8");
  expect(text.startsWith("<?xml")).toBe(true);
  expect(text).toContain("<svg");
  expect(text).toContain("Вписвания във всички версии на регистъра"); // title
  expect(text).toContain("Единица: брой вписвания"); // unit
  expect(text).toContain("Източник на данните:"); // source
  expect(text).toContain(`Ревизия: ${w.revision}`);
  expect(text).toContain("нищо не е интерполирано"); // note about gaps
  expect(text).not.toContain("<script");

  const png = await download(page, "national-history", "export-png");
  expect(png.name).toMatch(/\.png$/);
  expect(png.body.subarray(0, 8)).toEqual(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])); // a real PNG, not a renamed SVG
  expect(png.body.length).toBeGreaterThan(5000);
});

test("map export: SVG built from the same geometry, with legend, filters and NSI attribution", async ({ page, request }) => {
  const w = await world(request);
  const sport = w.sports.filter((s) => s.present)[0];
  const geo = await api(request, "/geometry/municipality");
  await page.goto(`/atlas?level=municipality&sport=${sport.id}`);
  await ready(page, "atlas-table");
  await expect(page.locator("[data-testid=choropleth-map] path.leaflet-interactive").first()).toBeVisible();
  const svg = await download(page, "atlas-frame", "export-svg");
  const text = svg.body.toString("utf-8");
  expect(text.startsWith("<?xml")).toBe(true);
  expect((text.match(/<path /g) ?? []).length).toBe(geo.features.length);
  if (!w.fixture) expect(text).toContain("Граници: НСИ, версия 2024.1 (към 31.12.2024)");
  expect(text).toContain(sport.name); // applied filter
  expect(text).toContain("Единица: брой вписвания");
  expect(text).toContain("exp-hatch"); // zero class keeps its hatch
  expect(text).toContain(`Ревизия: ${w.revision}`);
  expect(text).toContain("Неофициално приложение");
  const png = await download(page, "atlas-frame", "export-png");
  expect(png.body.subarray(1, 4).toString("ascii")).toBe("PNG");
  const csv = await download(page, "atlas-frame", "export-csv");
  const body = csv.body.toString("utf-8");
  expect(body).toContain(sport.id);
  expect(body.trim().split("\r\n").pop()).toContain(",unknown,"); // unknown geography is its own row
});
