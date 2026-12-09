import { expect, test, type Page } from '@playwright/test';

// FIX_SPEC_1 A1: no blank area below the footer
async function footerIsLast(page: Page) {
  await page.waitForLoadState('networkidle');
  const r = await page.evaluate(() => {
    const f = document.querySelector('footer')!.getBoundingClientRect();
    return { doc: document.documentElement.scrollHeight, footer: f.bottom + window.scrollY };
  });
  expect(Math.abs(r.doc - r.footer)).toBeLessThanOrEqual(1);
}

test('A1: the page ends at the footer (map and trends)', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('table.tbl tbody tr').first()).toBeVisible();
  await footerIsLast(page);
  await page.goto('/dinamika');
  await expect(page.getByRole('img', { name: 'Заличени клубове по година и спорт' })).toBeVisible();
  await footerIsLast(page);
  // the hidden data tables stay in the accessibility tree
  await expect(page.getByRole('table', { name: 'Заличени клубове по година и спорт' })).toBeAttached();
});

test('A5: info tip on touch — one tap shows, second tap hides, outside tap hides', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto('/');
  const btn = page.getByRole('button', { name: 'Повече за броя клубове' });
  const tip = page.getByRole('tooltip');
  await btn.tap();
  await expect(tip).toContainText('юридически лица');
  await btn.tap();
  await expect(tip).toBeHidden();
  await btn.tap();
  await expect(tip).toBeVisible();
  await page.getByRole('heading', { level: 1 }).tap();
  await expect(tip).toBeHidden();
  await ctx.close();
});

test('A5: info tip on desktop — hover shows, click keeps it open', async ({ page }) => {
  await page.goto('/');
  const btn = page.getByRole('button', { name: 'Повече за броя клубове' });
  await btn.hover();
  await expect(page.getByRole('tooltip')).toBeVisible();
  await btn.click();
  await page.mouse.move(600, 600);
  await expect(page.getByRole('tooltip')).toBeVisible();
});

for (const [name, size] of [['desktop', { width: 1280, height: 900 }], ['phone', { width: 390, height: 844 }]] as const) {
  test(`A6: scroll after navigation and collapse (${name})`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: size, isMobile: name === 'phone', hasTouch: name === 'phone' });
    const page = await ctx.newPage();
    await page.goto('/');
    const row = page.locator('table.tbl tbody tr').nth(3);
    await row.scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollBy(0, 40));
    const before = await page.evaluate(() => window.scrollY);
    expect(before).toBeGreaterThan(100);
    await page.waitForTimeout(150); // the scroll position is saved after scrolling stops
    // (a) a new page starts at the top
    await row.getByRole('link').click();
    await expect(page).toHaveURL(/\/obshtina\//);
    await expect(page.getByRole('heading', { name: 'Показатели' })).toBeVisible();
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
    // (b) back restores the table row
    await page.goBack();
    await expect(row).toBeInViewport();
    // (c) collapse brings the card title back into view
    await page.getByRole('button', { name: /^Покажи всички 265$/ }).click();
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.getByRole('button', { name: 'Покажи първите 10' }).click();
    await expect(page.getByRole('heading', { name: 'Общини', exact: true })).toBeInViewport();
    await expect(page.getByRole('button', { name: /^Покажи всички 265$/ })).toBeFocused();
    // profile „Клубове по спорт“
    await page.goto('/obshtina/QAA01');
    await page.getByRole('button', { name: /^Всички \d+ спорта$/ }).click();
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.getByRole('button', { name: 'Покажи по-малко' }).first().click();
    await expect(page.getByRole('heading', { name: 'Клубове по спорт' })).toBeInViewport();
    // sports list
    await page.goto('/sportove');
    await page.getByRole('button', { name: /^Покажи всички \d+$/ }).click();
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.getByRole('button', { name: 'Покажи първите 15' }).click();
    await expect(page.getByRole('heading', { name: 'Клубове по спорт' })).toBeInViewport();
    await ctx.close();
  });
}

test('A6: changing the version keeps the scroll position', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('table.tbl tbody tr').first()).toBeVisible();
  await page.getByRole('button', { name: /Данни към/ }).click();
  await page.evaluate(() => window.scrollTo(0, 500));
  await page.waitForTimeout(150);
  const y = await page.evaluate(() => window.scrollY);
  expect(y).toBeGreaterThan(300);
  // choose a chip without Playwright scrolling it into view
  await page.getByRole('dialog', { name: 'Версия на регистъра' }).getByTitle('04.2022', { exact: true }).dispatchEvent('click');
  await expect(page).toHaveURL(/v=2022-04/);
  await expect(page.locator('.tile').first().locator('.kv')).not.toHaveText('');
  expect(await page.evaluate(() => window.scrollY)).toBe(y);
});
