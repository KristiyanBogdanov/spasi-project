import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";

export const API = "/api/v1";

export async function api<T = any>(request: APIRequestContext, path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== "")) as Record<string, string>;
  const res = await request.get(`${API}${path}`, { params: clean });
  expect(res.status(), `${path} ${JSON.stringify(clean)}`).toBe(200);
  return (await res.json()) as T;
}

/** Numbers are formatted for people (bg-BG); strip the grouping before comparing with the API. */
export function num(text: string | null): number {
  const cleaned = (text ?? "").replace(/[\s  ]/g, "").replace("−", "-").replace("+", "");
  const m = cleaned.match(/-?\d+/);
  if (!m) throw new Error(`no number in "${text}"`);
  return Number(m[0]);
}

export async function kpi(page: Page, testId: string): Promise<number> {
  return num(await page.getByTestId(testId).locator("[data-kpi-value]").textContent());
}

export function label(l: string): string {
  const p = l.split("-");
  return p.length === 3 ? `${p[2]}.${p[1]}.${p[0]}` : `${p[1]}.${p[0]}`;
}

export async function ready(page: Page, testId: string): Promise<void> {
  await expect(page.getByTestId(testId)).toBeVisible();
  await expect(page.getByTestId("state-loading")).toHaveCount(0);
}

export async function rowValue(table: Locator, key: string, col: string): Promise<string> {
  return ((await table.locator(`tr[data-row="${key}"] td[data-col="${col}"]`).textContent()) ?? "").trim();
}

export interface World {
  revision: string;
  snaps: string[];
  latest: string;
  districts: { code: string; name: string }[];
  municipalities: { code: string; name: string; district_code: string }[];
  sports: { id: string; name: string; present: boolean }[];
  federations: { id: string; name: string }[];
  catalog: boolean;
  fixture: boolean;
}

export async function world(request: APIRequestContext): Promise<World> {
  const caps = await api(request, "/capabilities");
  const snaps = (await api(request, "/snapshots")).data.active.map((s: any) => s.label) as string[];
  const dims = (await api(request, "/dimensions")).data;
  return {
    revision: caps.current_revision,
    snaps,
    latest: snaps[snaps.length - 1],
    districts: dims.districts,
    municipalities: dims.municipalities,
    sports: dims.sports.filter((s: any) => !s.unknown),
    federations: dims.federations.filter((f: any) => f.id !== "000"),
    catalog: caps.catalog,
    fixture: caps.data_mode === "fixture",
  };
}
