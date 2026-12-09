import { expect, test } from '@playwright/test';

test('sports: ranking, search, change toggle, heatmap', async ({ page }) => {
  const sports = (await (await page.request.get('/api/sports')).json()).items.filter((x: { clubs: number }) => x.clubs > 0);
  await page.goto('/sportove');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Спортове и федерации');
  const rank = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове по спорт' }) });
  await expect(rank.locator('.rrow')).toHaveCount(Math.min(15, sports.length));
  await expect(rank.locator('.rrow').first().locator('.rval')).toHaveText(String(sports[0].clubs));
  await rank.getByRole('searchbox', { name: 'Търси спорт' }).fill('борба');
  await expect(rank.locator('.rrow')).toHaveCount(1);
  await rank.getByRole('searchbox', { name: 'Търси спорт' }).fill('няма');
  await expect(page.getByText('Няма спорт, който съдържа „няма“.')).toBeVisible();
  await rank.getByRole('searchbox', { name: 'Търси спорт' }).fill('');
  const chg = page.locator('section', { has: page.getByRole('heading', { name: 'Изменение по спорт' }) });
  await chg.getByRole('button', { name: 'Общини с клуб' }).click();
  await expect(page).toHaveURL(/chg=munis/);
  const heat = page.locator('section', { has: page.getByRole('heading', { name: 'Спортове по области' }) });
  await expect(heat.locator('tbody tr')).toHaveCount(28);
  await page.screenshot({ path: 'test-results/sports-1280.png', fullPage: true });
  await page.getByRole('button', { name: 'Федерации' }).click();
  await expect(page.getByRole('heading', { name: 'Клубове по федерация' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Спортове по области' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Общини с клуб' })).toHaveCount(0);
});

test('sport name opens the sport profile', async ({ page }) => {
  await page.goto('/sportove');
  await page.getByRole('link', { name: 'футбол', exact: true }).click();
  await expect(page).toHaveURL(/\/sport\/futbol/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Футбол');
});

test('sport profile: tiles, map, side list, levels, clubs', async ({ page }) => {
  const p = await (await page.request.get('/api/sports/futbol')).json();
  await page.goto('/sport/futbol');
  await expect(page.getByRole('navigation', { name: 'Път' })).toContainText('Спортове›Футбол');
  await expect(page.locator('.tile').first().locator('.kv')).toHaveText(String(p.clubs));
  await expect(page.getByRole('heading', { name: 'Общини с най-много клубове' })).toBeVisible();
  await page.getByRole('button', { name: 'Области' }).click();
  await expect(page.getByRole('heading', { name: 'Клубове по области' })).toBeVisible();
  await page.getByRole('group', { name: 'Показател' }).getByRole('button', { name: 'Изменение' }).click();
  await expect(page.getByRole('heading', { name: 'Изменение в броя клубове по области' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Най-голямо изменение' })).toBeVisible();
  await page.getByLabel('Област').selectOption('QAA');
  await expect(page).toHaveURL(/district=QAA/);
  await expect(page.locator('table.clubs tbody tr').first()).toBeVisible();
  const [csv] = await Promise.all([page.waitForEvent('download'), page.locator('section', { has: page.getByRole('heading', { name: 'Клубове', exact: true }) }).getByRole('button', { name: 'CSV' }).click()]);
  expect(csv.suggestedFilename()).toBe('sportatlas_klubove_futbol_alfa_2026-09-25.csv');
  await page.screenshot({ path: 'test-results/sport-1280.png', fullPage: true });
});

test('unknown sport', async ({ page }) => {
  await page.goto('/sport/nyama-takav');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Няма такава страница');
});

test('sports on a phone', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto('/sportove');
  await expect(page.locator('table.heat th.stick').first()).toBeVisible();
  await page.screenshot({ path: 'test-results/sports-390.png', fullPage: true });
  await ctx.close();
});
