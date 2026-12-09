import { expect, test } from '@playwright/test';

test('trends: line, flows, window sum, deletions toggle and exports', async ({ page }) => {
  const t = await (await page.request.get('/api/trends')).json();
  await page.goto('/dinamika');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Динамика');
  await expect(page.getByRole('img', { name: 'Брой клубове във всяка версия на регистъра' })).toBeVisible();
  await expect(page.getByRole('img', { name: 'Вписани и отпаднали клубове между версиите' })).toBeVisible();
  await expect(page.getByText(`21.08.2025 – 25.09.2026: +${t.window.added} / −${t.window.removed}`)).toBeVisible();
  await expect(page.getByRole('img', { name: 'Заличени клубове по година и спорт' })).toBeVisible();
  await page.getByRole('button', { name: 'По основание' }).click();
  await expect(page).toHaveURL(/del=reason/);
  await expect(page.getByRole('img', { name: 'Заличени клубове по година и основание' })).toBeVisible();
  await expect(page.locator('span', { hasText: 'Прекратено членство във федерацията' }).first()).toBeVisible();
  await expect(page.getByRole('columnheader', { name: 'Прекратено членство във федерацията' })).toBeAttached(); // hidden data table for screen readers
  const card = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове във всяка версия на регистъра' }) });
  const [png] = await Promise.all([page.waitForEvent('download'), card.getByRole('button', { name: 'PNG' }).click()]);
  expect(png.suggestedFilename()).toBe('sportatlas_dinamika_2026-09-25.png');
  const [csv] = await Promise.all([page.waitForEvent('download'), card.getByRole('button', { name: 'CSV' }).click()]);
  expect(csv.suggestedFilename()).toBe('sportatlas_dinamika_2026-09-25_vs_2025-08-21.csv');
  await page.screenshot({ path: 'test-results/trends-1280.png', fullPage: true });
});

test('trends follow the selected versions', async ({ page }) => {
  const t = await (await page.request.get('/api/trends?v=2025-08-21&b=2021-01')).json();
  await page.goto('/dinamika?v=2025-08-21&b=2021-01');
  await expect(page.getByText(`01.2021 – 21.08.2025: +${t.window.added} / −${t.window.removed}`)).toBeVisible();
});

test('trends on a phone', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto('/dinamika');
  await expect(page.getByRole('img', { name: 'Брой клубове във всяка версия на регистъра' })).toBeVisible();
  await page.screenshot({ path: 'test-results/trends-390.png', fullPage: true });
  await ctx.close();
});
