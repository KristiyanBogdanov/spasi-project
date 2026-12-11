import { expect, test } from '@playwright/test';

test('Динамика card 1: chart / table switch', async ({ page }) => {
  const meta = await (await page.request.get('/api/meta')).json();
  await page.goto('/dinamika');
  const card = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове във всяка версия на регистъра' }) });
  const sw = card.getByRole('group', { name: 'Изглед' });
  await expect(sw.getByRole('button', { name: 'Графика' })).toHaveAttribute('aria-pressed', 'true');
  await expect(card.getByRole('table', { name: 'Брой клубове във всяка версия на регистъра' })).toBeAttached(); // hidden table
  const top = await card.evaluate((el) => el.getBoundingClientRect().top + window.scrollY);
  await sw.getByRole('button', { name: 'Таблица' }).click();
  await expect(sw.getByRole('button', { name: 'Таблица' })).toHaveAttribute('aria-pressed', 'true');
  await expect(sw.getByRole('button', { name: 'Графика' })).toHaveAttribute('aria-pressed', 'false');
  const table = card.getByRole('table', { name: 'Клубове във всяка версия на регистъра' });
  await expect(table).toBeVisible();
  await expect(table.locator('thead th')).toHaveText(['Версия', 'Клубове', 'Вписани', 'Отпаднали']);
  await expect(table.locator('tbody tr')).toHaveCount(meta.versions.length);
  await expect(table.locator('tbody tr').first().locator('td').nth(1)).toHaveText('–');
  await expect(card.getByRole('table', { name: 'Брой клубове във всяка версия на регистъра' })).toHaveCount(0); // no duplicate
  await expect(card.getByRole('img')).toHaveCount(0);
  expect(await card.evaluate((el) => el.getBoundingClientRect().top + window.scrollY)).toBe(top); // the page does not move
  // opened at the bottom: the latest version is visible
  await expect(table.locator('tbody tr').last()).toBeInViewport();
  const [png] = await Promise.all([page.waitForEvent('download'), card.getByRole('button', { name: 'PNG' }).click()]);
  expect(png.suggestedFilename()).toBe('sportatlas_dinamika_2026-09-25.png');
  await sw.getByRole('button', { name: 'Графика' }).click();
  await expect(card.getByRole('img', { name: 'Брой клубове във всяка версия на регистъра' })).toBeVisible();
});

test('Динамика card 2: table follows the grouping toggle', async ({ page }) => {
  const reason = await (await page.request.get('/api/deletions?by=reason')).json();
  await page.goto('/dinamika');
  const card = page.locator('section', { has: page.getByRole('heading', { name: 'Заличени клубове по година' }) });
  await card.getByRole('group', { name: 'Изглед' }).getByRole('button', { name: 'Таблица' }).click();
  const table = card.getByRole('table', { name: 'Заличени клубове по година' });
  await expect(table).toBeVisible();
  await card.getByRole('button', { name: 'По основание' }).click();
  await expect(table.locator('thead th')).toHaveText(['Година', ...reason.keys.map((k: { key: string; label: string }) => (k.key === 'other' ? 'други' : k.label)), 'Общо']);
  await expect(table.locator('tbody tr')).toHaveCount(reason.years.length);
  await expect(table.locator('tbody tr').last().locator('th')).toHaveText('2026 (до 25.09)');
});

test('profiles: table view with one and with several places', async ({ page }) => {
  await page.goto('/obshtina/QAA01');
  const card = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове във времето' }) });
  await card.getByRole('button', { name: 'Таблица' }).click();
  await expect(card.getByRole('table', { name: 'Клубове във времето' }).locator('thead th')).toHaveText(['Версия', 'Клубове']);
  await page.goto('/obshtina/QAA01?cmp=QAA02,QAA03');
  await card.getByRole('button', { name: 'Таблица' }).click();
  await expect(card.getByRole('table', { name: 'Клубове във времето' }).locator('thead th')).toHaveText(['Версия', 'Алфа', 'Алфа 2', 'Алфа 3']);
  await page.goto('/sport/futbol');
  await card.getByRole('button', { name: 'Таблица' }).click();
  await expect(card.getByRole('table', { name: 'Клубове във времето' }).locator('thead th')).toHaveText(['Версия', 'Клубове']);
});
