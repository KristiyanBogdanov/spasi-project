import { expect, test, type Page } from '@playwright/test';

async function overview(page: Page, v = '') {
  return (await page.request.get('/api/overview' + (v ? '?v=' + v : ''))).json();
}

const nbsp = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');

test('home: tiles, map, panel and table', async ({ page }) => {
  const ov = await overview(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Спортни клубове в България');
  await expect(page.locator('.tile').first().locator('.kv')).toHaveText(nbsp(ov.clubs));
  await expect(page.getByRole('img', { name: 'Карта на България: Клубове' })).toBeVisible();
  await expect(page.locator('.legend .lt')).toHaveText('Клубове');
  await expect(page.getByRole('complementary', { name: 'Избрано място' }).locator('.pname')).toHaveText('Алфа');
  await expect(page.locator('table.tbl tbody tr')).toHaveCount(10);
  await page.getByRole('button', { name: /^Покажи всички 265$/ }).click();
  await expect(page.locator('table.tbl tbody tr')).toHaveCount(265);
  await page.screenshot({ path: 'test-results/map-1280.png', fullPage: true });
});

test('version panel recomputes the numbers', async ({ page }) => {
  const old = await overview(page, '2022-04');
  await page.goto('/');
  await page.getByRole('button', { name: /Данни към/ }).click();
  const dialog = page.getByRole('dialog', { name: 'Версия на регистъра' });
  await dialog.getByTitle('04.2022', { exact: true }).click();
  await expect(page).toHaveURL(/v=2022-04/);
  await expect(page.locator('.tile').first().locator('.kv')).toHaveText(nbsp(old.clubs));
  await expect(page.getByRole('button', { name: /Сравнение с/ })).toContainText(old.b.slice(5, 7) + '.' + old.b.slice(0, 4));
  await dialog.getByRole('button', { name: 'Готово' }).click();
  await expect(dialog).toBeHidden();
});

test('comparison panel disables versions not older than the selected one', async ({ page }) => {
  await page.goto('/?v=2025-08-21');
  await page.getByRole('button', { name: /Сравнение с/ }).click();
  const dialog = page.getByRole('dialog', { name: 'Сравнение с' });
  await expect(dialog.getByTitle('26.09.2026'.replace('26', '25'), { exact: true })).toHaveAttribute('aria-disabled', 'true');
  await expect(dialog.getByTitle('21.08.2025 — избраната версия')).toHaveAttribute('aria-disabled', 'true');
  await dialog.getByTitle('01.2021', { exact: true }).click();
  await expect(page).toHaveURL(/b=2021-01/);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
});

test('sport filter changes map, panel and table', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Спорт Всички спортове' }).click();
  await page.getByRole('searchbox', { name: 'Търси спорт' }).fill('футб');
  await page.getByRole('option', { name: 'Футбол' }).click();
  await expect(page).toHaveURL(/sport=futbol/);
  await expect(page.locator('.mapcard .card-sub')).toHaveText('Футбол');
  await expect(page.getByRole('button', { name: 'Спортове', exact: true })).toHaveCount(0);
  await expect(page.locator('.pstat .l').first()).toContainText('по футбол');
  await expect(page.locator('.pstat .l').nth(1)).toHaveText('от клубовете');
  await expect(page.getByRole('heading', { name: 'Общини · футбол' })).toBeVisible();
});

test('table search empty state and clear', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('searchbox', { name: 'Търси община' }).fill('няма такава');
  await expect(page.getByText('Няма община, която съдържа „няма такава“.')).toBeVisible();
  await page.getByRole('button', { name: 'Изчисти търсенето' }).click();
  await expect(page.locator('table.tbl tbody tr')).toHaveCount(10);
});

test('district level and change measure', async ({ page }) => {
  await page.goto('/?sel=QAA01');
  await page.getByRole('button', { name: 'Области' }).click();
  await expect(page).toHaveURL(/level=d/);
  await expect(page).toHaveURL(/sel=QAA/);
  await expect(page.locator('.pkind')).toHaveText('Област');
  await page.getByRole('group', { name: 'Показател' }).getByRole('button', { name: 'Изменение' }).click();
  await expect(page.getByRole('heading', { name: 'Изменение в броя клубове по области' })).toBeVisible();
  await expect(page.locator('table.tbl tbody tr')).toHaveCount(10);
});

test('map PNG and CSV downloads', async ({ page }) => {
  await page.goto('/');
  const [png] = await Promise.all([page.waitForEvent('download'), page.locator('.mapcard .btn-export', { hasText: 'PNG' }).click()]);
  expect(png.suggestedFilename()).toBe('sportatlas_karta_obshtini_2026-09-25.png');
  const [csv] = await Promise.all([page.waitForEvent('download'), page.locator('.mapcard .btn-export', { hasText: 'CSV' }).click()]);
  expect(csv.suggestedFilename()).toBe('sportatlas_obshtini_2026-09-25_vs_2025-08-21.csv');
});

test('phone layout', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto('/');
  await expect(page.locator('.pill .pl-sm').first()).toHaveText('Към');
  await expect(page.locator('th', { hasText: '№' })).toBeHidden();
  await page.screenshot({ path: 'test-results/map-390.png', fullPage: true });
  await ctx.close();
});
