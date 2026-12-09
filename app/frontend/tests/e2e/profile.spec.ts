import { expect, test } from '@playwright/test';

test('municipality profile: indicators, time chart, sports and clubs', async ({ page }) => {
  const p = await (await page.request.get('/api/places/QAA01')).json();
  await page.goto('/obshtina/QAA01');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Община Алфа');
  await expect(page.getByRole('navigation', { name: 'Път' })).toContainText('Карта›Област Алфа›Община Алфа');
  const ind = page.locator('table.ind');
  await expect(ind.locator('thead th')).toHaveText(['', 'Алфа', 'Област Алфа', 'България']);
  await expect(ind.locator('tbody tr').first().locator('td').nth(1)).toHaveText(String(p.clubs));
  await expect(page.getByRole('img', { name: 'Брой клубове във всяка версия на регистъра' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Клубове по спорт' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Клубове в Община Алфа' })).toBeVisible();
  await expect(page.locator('table.clubs tbody tr')).toHaveCount(Math.min(50, p.clubs));
  await page.getByRole('searchbox', { name: 'Търси клуб' }).fill('няма такъв клуб');
  await expect(page.getByText('Няма клуб с това име в общината.')).toBeVisible();
  await page.screenshot({ path: 'test-results/profile-1280.png', fullPage: true });
});

test('add and remove a compared municipality', async ({ page }) => {
  await page.goto('/obshtina/QAA01');
  await page.getByRole('button', { name: '+ Сравни с община' }).click();
  const dlg = page.getByRole('dialog', { name: 'Добави община за сравнение' });
  await expect(dlg.getByText('Можете да сравните до 3 общини.')).toBeVisible();
  await dlg.locator('.opt').first().click();
  await expect(dlg).toBeHidden();
  await expect(page).toHaveURL(/cmp=QAA/);
  await expect(page.locator('table.ind thead th')).toHaveCount(5);
  await expect(page.getByText('Община Алфа', { exact: true }).first()).toBeVisible();
  await page.getByRole('button', { name: '+ Сравни с община' }).click();
  await expect(page.getByText('Можете да добавите още една община.')).toBeVisible();
  await page.getByRole('searchbox', { name: 'Име на община' }).fill('Бета');
  await page.locator('.opt', { hasText: 'Бета' }).first().click();
  await expect(page.getByRole('button', { name: '+ Сравни с община' })).toHaveCount(0);
  await expect(page.locator('table.ind thead th')).toHaveCount(7); // 3 places + 2 districts + България
  await page.getByRole('button', { name: 'Премахни от сравнението' }).last().click();
  await expect(page.locator('table.ind thead th')).toHaveCount(5);
});

test('district profile and unknown place', async ({ page }) => {
  await page.goto('/oblast/QAA');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Област Алфа');
  await expect(page.locator('table.ind thead th')).toHaveText(['', 'Алфа', 'България']);
  await expect(page.locator('table.clubs thead th').nth(3)).toHaveText('Община');
  await page.goto('/obshtina/XXX99');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Няма такава страница');
});

test('profile exports', async ({ page }) => {
  await page.goto('/obshtina/QAA01');
  const time = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове във времето' }) });
  const [png] = await Promise.all([page.waitForEvent('download'), time.getByRole('button', { name: 'PNG' }).click()]);
  expect(png.suggestedFilename()).toBe('sportatlas_klubove-vav-vremeto_alfa_2026-09-25.png');
  const clubs = page.locator('section', { has: page.getByRole('heading', { name: 'Клубове в Община Алфа' }) });
  const [csv] = await Promise.all([page.waitForEvent('download'), clubs.getByRole('button', { name: 'CSV' }).click()]);
  expect(csv.suggestedFilename()).toBe('sportatlas_klubove_alfa_2026-09-25.csv');
});

test('profile on a phone', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto('/obshtina/QAA01');
  await expect(page.locator('table.clubs th', { hasText: 'Федерация' })).toBeHidden();
  await page.screenshot({ path: 'test-results/profile-390.png', fullPage: true });
  await ctx.close();
});
