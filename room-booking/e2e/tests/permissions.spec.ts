import type { Page } from '@playwright/test';
import { expect, settled, test } from '../support/fixtures.ts';

// AUTH-08: an admin lets someone manage single things. The menu and pages follow; the server decides (pytest test_permissions.py).
const EVERYONE = ['bookings', 'find', 'floors', 'help', 'schedule', 'settings', 'waitlist', 'week', 'workshops'];
const menu = (page: Page) => page.getByTestId('nav').getByRole('link').evaluateAll((links) => links.map((a) => (a.getAttribute('href') ?? '').replace('#/', '')).sort());
const sections = (page: Page) => page.getByRole('main').locator('.segmented a').evaluateAll((links) => links.map((a) => (a.getAttribute('data-testid') ?? '').replace('admin-', '')));

test('an admin ticks what Bo may manage; Bo is told, and gets exactly those pages', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  const bo = page.locator('[data-testid="user-row"][data-user-id="U-BO"]');
  await bo.getByTestId('edit-user').click();
  await page.getByTestId('user-permissions-rooms').check();
  await page.getByTestId('user-permissions-closures').check();
  await page.getByTestId('user-dialog-submit').click();
  await expect(bo.getByTestId('user-permissions-cell')).toHaveText('Rooms and maintenance, Closures and holidays');
  expect((await (await as('bo')).json('GET', '/auth/me')).body.user.permissions).toEqual(['rooms', 'closures']);

  await page.goto('about:blank');
  await signIn('bo', '#/notifications');
  await expect(page.getByRole('main')).toContainText('You may now: manage rooms and maintenance, manage closures.');
  expect(await menu(page)).toEqual([...EVERYONE, 'admin'].sort());
  await page.getByTestId('nav-admin').click();
  await expect(page.getByTestId('admin-room-row')).toHaveCount(9);
  expect(await sections(page)).toEqual(['rooms', 'closures']);
  await page.goto('/#/admin?section=users');                                   // typed by hand: not theirs
  await expect(page.getByTestId('admin-rooms')).toHaveAttribute('aria-current', 'page');
});

test('changing something else about a person keeps the permissions they have', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  expect((await fran.json('PATCH', '/users/U-BO', { permissions: ['rooms', 'audit'] })).status).toBe(200);
  await signIn('fran', '#/admin?section=users');
  await page.locator('[data-testid="user-row"][data-user-id="U-BO"]').getByTestId('edit-user').click();
  await expect(page.getByTestId('user-permissions-rooms')).toBeChecked();
  await expect(page.getByTestId('user-permissions-audit')).toBeChecked();
  await expect(page.getByTestId('user-permissions-floors')).not.toBeChecked();
  await page.getByTestId('user-name').fill('Bo Marsh-Lind');
  await page.getByTestId('user-dialog-submit').click();
  await expect(page.locator('[data-testid="user-row"][data-user-id="U-BO"]')).toContainText('Bo Marsh-Lind');
  const bo = (await fran.json('GET', '/users')).body.users.find((u: { id: string }) => u.id === 'U-BO');
  expect([bo.displayName, bo.permissions]).toEqual(['Bo Marsh-Lind', ['rooms', 'audit']]);
});

for (const [permission, pages, own] of [
  ['floors', ['admin'], ['floors']], ['rooms', ['admin'], ['rooms']], ['closures', ['admin'], ['closures']], ['waitlist', ['admin'], ['waitlist']],
  ['settings', ['admin'], ['settings']], ['bookings', ['all'], []], ['approvals', ['approvals'], []], ['support', ['support'], []],
  ['reports', ['reports'], []], ['audit', ['audit'], []],
] as const) {
  test(`with only "${permission}", the extra pages are ${pages.join(', ')}, and they work without a refused call`, async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('PATCH', '/users/U-BO', { permissions: [permission] })).status).toBe(200);
    const refused: string[] = [];
    page.on('response', (r) => { if (r.status() >= 400) refused.push(`${r.status()} ${r.url()}`); });
    await signIn('bo', `#/${pages[0]}`);
    await expect(page.getByTestId(`nav-${pages[0]}`)).toHaveAttribute('aria-current', 'page');
    await settled(page);
    expect(await menu(page)).toEqual([...EVERYONE, ...pages].sort());
    expect(await sections(page)).toEqual(own);
    expect(refused).toEqual([]);
  });
}

test('with "approvals" Bo can approve; an auditor sees the same list without buttons', async ({ page, signIn, as }) => {
  const held = await (await as('ada')).book({ roomId: 'R-EMBER', attendeeCount: 14, title: 'All hands' });
  expect((await (await as('fran')).json('PATCH', '/users/U-BO', { permissions: ['approvals'] })).status).toBe(200);
  await signIn('aud', '#/approvals');
  await expect(page.getByTestId('approval-row')).toHaveCount(1);
  await expect(page.getByTestId('approve')).toHaveCount(0);
  await page.goto('about:blank');
  await signIn('bo', '#/approvals');
  await page.getByTestId('approve').click();
  await expect(page.getByTestId('approvals-empty')).toBeVisible();
  expect((await (await as('ada')).get(held.id)).status).toBe('active');
});
