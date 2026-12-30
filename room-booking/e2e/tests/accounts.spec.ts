import type { Page } from '@playwright/test';
import { expect, test, type ApiUser } from '../support/fixtures.ts';

// AUTH-09: looking after accounts on Admin > Users, facility admins above all; and VIEW-17, the side menu.
const row = (page: Page, id: string) => page.locator(`[data-testid="user-row"][data-user-id="${id}"]`);
const save = (page: Page, dialog = 'user-dialog') => page.getByTestId(`${dialog}-submit`).click();
const account = async (fran: ApiUser, id: string) => (await fran.json('GET', '/users')).body.users.find((u: { id: string }) => u.id === id);

test('the page names the admins; making one asks first, and closing the question changes nothing', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('fran', '#/admin?section=users');
  await expect(page.getByTestId('admins-line')).toContainText('Facility admins: Fran Duval.');
  const promote = async () => {
    await row(page, 'U-BO').getByTestId('edit-user').click();
    await page.getByTestId('user-role').selectOption('admin');
    await save(page);
    await expect(page.getByTestId('user-confirm-intro')).toHaveText('Make Bo Marsh a facility admin? They may then do everything, including managing accounts and other admins.');
  };
  await promote();
  await page.getByTestId('user-confirm-close').click();
  expect((await account(fran, 'U-BO')).role).toBe('employee');
  await promote();
  await save(page, 'user-confirm');
  await expect(page.getByTestId('admins-line')).toContainText('Facility admins: Bo Marsh, Fran Duval.');
  expect((await account(fran, 'U-BO')).role).toBe('admin');

  await row(page, 'U-BO').getByTestId('edit-user').click();
  await page.getByTestId('user-role').selectOption('employee');
  await save(page);
  await expect(page.getByTestId('user-confirm-intro')).toHaveText('Bo Marsh will no longer be a facility admin, but: Employee. Continue?');
  await save(page, 'user-confirm');
  await expect(page.getByTestId('admins-line')).toContainText('Facility admins: Fran Duval.');
  expect((await account(fran, 'U-BO')).role).toBe('employee');
});

test('the dialog tells managing and booking for someone apart, and shows only what fits the role', async ({ page, signIn }) => {
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-BO').getByTestId('edit-user').click();
  const helpers = page.getByRole('group', { name: 'Who may book in the name of Bo Marsh' });
  await expect(helpers.getByRole('checkbox')).toHaveCount(1);
  await expect(helpers).toContainText('Cy Okafor');                                          // the only assistant
  await expect(page.getByRole('dialog')).toContainText('This does not make them an admin.');
  const permissions = page.getByRole('group', { name: 'May manage' });
  await expect(permissions).toBeVisible();
  await expect(page.getByRole('dialog')).toContainText('Books for themself. Give single permissions below');
  for (const [role, says] of [['admin', 'May do everything, including managing accounts and other admins.'], ['auditor', 'Reads all bookings, reports and the audit log, and changes nothing.']]) {
    await page.getByTestId('user-role').selectOption(role);
    await expect(page.getByRole('dialog')).toContainText(says);
    await expect(permissions).toBeHidden();
  }
  await page.getByTestId('user-role').selectOption('assistant');
  await expect(permissions).toBeVisible();
});

test('ticking who may book for someone is stored for exactly that person', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-BO').getByTestId('edit-user').click();
  await page.getByTestId('user-delegates-U-CY').check();
  await save(page);
  await expect(row(page, 'U-BO')).toContainText('Cy Okafor');
  const fran = await as('fran');
  expect([(await account(fran, 'U-BO')).delegates.map((d: { id: string }) => d.id), (await account(fran, 'U-CY')).role]).toEqual([['U-CY'], 'assistant']);
});

test('a locked person is shown as locked; a new password, after asking, lets them in again', async ({ page, signIn, as }) => {
  const [fran, ada] = [await as('fran'), await as('ada')];
  for (let n = 0; n < 5; n += 1) await ada.json('POST', '/auth/login', { username: 'ada', password: 'wrong-password' });
  await signIn('fran', '#/admin?section=users');
  await expect(row(page, 'U-ADA').getByTestId('user-locked')).toHaveText('Locked until 4 Jan 2027, 08:15');
  await expect(row(page, 'U-BO').getByTestId('user-locked')).toHaveCount(0);
  await row(page, 'U-ADA').getByTestId('edit-user').click();
  await expect(page.getByTestId('user-new-password')).toHaveValue('');
  await page.getByTestId('user-new-password').fill('quite-new-pass');
  await save(page);
  await expect(page.getByTestId('user-confirm-intro')).toHaveText('Give Ada Lindqvist a new password? They are signed out everywhere and their API keys end.');
  await save(page, 'user-confirm');
  await expect(row(page, 'U-ADA').getByTestId('user-locked')).toHaveCount(0);
  expect((await ada.json('GET', '/bookings')).status).toBe(401);                              // the old API key

  await page.getByTestId('sign-out').click();
  await page.getByTestId('signin-username').fill('ada');
  await page.getByTestId('signin-password').fill('quite-new-pass');
  await page.getByTestId('signin-submit').click();
  await expect(page.getByTestId('current-user')).toContainText('Ada Lindqvist');
  expect((await account(fran, 'U-ADA')).lastSignInAt).toBe('2027-01-04T07:00:00+00:00');
});

test('AUTH-06: unticking the last person who may book for someone ends that right', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-ADA').getByTestId('edit-user').click();
  await page.getByTestId('user-delegates-U-CY').uncheck();
  await save(page);
  await expect(row(page, 'U-ADA')).not.toContainText('Cy Okafor');
  expect((await account(await as('fran'), 'U-ADA')).delegates).toEqual([]);
});

test('AUTH-09: making somebody an auditor hides who may book for them, and ends it', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-ADA').getByTestId('edit-user').click();
  const helpers = page.getByRole('group', { name: 'Who may book in the name of Ada Lindqvist' });
  await expect(helpers).toBeVisible();
  await page.getByTestId('user-role').selectOption('auditor');
  await expect(helpers).toBeHidden();
  await save(page);
  await expect(row(page, 'U-ADA')).toContainText('Auditor');
  expect((await account(await as('fran'), 'U-ADA')).delegates).toEqual([]);
});

test('changing only the name keeps the password and who may book for them, and asks nothing', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-ADA').getByTestId('edit-user').click();
  await page.getByTestId('user-name').fill('Ada Lind');
  await save(page);
  await expect(row(page, 'U-ADA')).toContainText('Ada Lind');
  await expect(page.getByRole('dialog')).toBeHidden();
  expect((await ada.json('GET', '/bookings')).status).toBe(200);
  expect((await account(await as('fran'), 'U-ADA')).delegates.map((d: { id: string }) => d.id)).toEqual(['U-CY']);
});

test('deactivating asks first and says what ends', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('fran', '#/admin?section=users');
  const leave = async () => {
    await row(page, 'U-BO').getByTestId('edit-user').click();
    await page.getByTestId('user-active').uncheck();
    await save(page);
    await expect(page.getByTestId('user-confirm-intro')).toContainText('Deactivate Bo Marsh? Future bookings are cancelled');
  };
  await leave();
  await page.getByTestId('user-confirm-close').click();
  expect((await account(fran, 'U-BO')).active).toBe(true);
  await leave();
  await save(page, 'user-confirm');
  await expect(row(page, 'U-BO').getByTestId('entry-status')).toHaveText('Inactive');
  expect((await account(fran, 'U-BO')).active).toBe(false);
});

test('on their own account an admin is told that another admin has to change it', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-FRAN').getByTestId('edit-user').click();
  await expect(page.getByTestId('user-role')).toBeDisabled();
  await expect(page.getByTestId('user-active')).toHaveCount(0);
  await expect(page.getByTestId('user-new-password')).toHaveCount(0);
  await expect(page.getByRole('dialog')).toContainText('Another facility admin has to change your role');
  await page.getByTestId('user-name').fill('Fran D.');
  await save(page);
  await expect(row(page, 'U-FRAN')).toContainText('Fran D.');
  expect(await account(await as('fran'), 'U-FRAN')).toMatchObject({ role: 'admin', active: true, displayName: 'Fran D.' });
});

test('a refusal after the question is still shown', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  await signIn('fran', '#/admin?section=users');
  await row(page, 'U-ADA').getByTestId('edit-user').click();
  await page.getByTestId('user-new-password').fill('short');
  await save(page);
  await save(page, 'user-confirm');
  await expect(page.getByTestId('admin-error')).toContainText('password must be 10 to 128 characters');
  expect((await ada.json('GET', '/bookings')).status).toBe(200);                              // nothing was ended
});

test('E-47: the other forms that ask first show a late refusal too', async ({ page, signIn, as }) => {
  await (await as('ada')).book({ title: 'Planning', date: '2027-01-07', start: '10:00', end: '11:00' });
  await page.route('**/rooms/R-CEDAR?cancelOutside=true', (route) => route.fulfill({ status: 503, contentType: 'application/json',
    body: JSON.stringify({ error: { code: 'STORAGE_UNAVAILABLE', message: 'The database is unavailable; nothing was changed', requestId: 'r' } }) }));
  await signIn('fran', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await page.getByTestId('room-active-to').fill('06/01/2027');
  await save(page, 'room-dialog');
  await save(page, 'dates-confirm');
  await expect(page.getByTestId('toast')).toContainText('The database is unavailable; nothing was changed');
});

test.describe('VIEW-17: the menu', () => {
  const place = (page: Page) => page.evaluate(() => {
    const box = (s: string) => document.querySelector(s)!.getBoundingClientRect();
    const links = [...document.querySelectorAll('#nav a')].map((a) => a.getBoundingClientRect());
    return { beside: box('#nav').right <= box('main').left + 1, above: box('#nav').bottom <= box('main').top + 1,
      oneColumn: new Set(links.map((l) => Math.round(l.left))).size === 1, inView: links.every((l) => l.right <= window.innerWidth) };
  });

  for (const width of [900, 1280]) {
    test(`at ${width} px it stands beside the page, grouped by purpose`, async ({ page, signIn }) => {
      await page.setViewportSize({ width, height: 900 });
      await signIn('fran', '#/find');
      await expect(page.getByTestId('nav').getByRole('group')).toHaveCount(3);
      await expect(page.getByRole('group', { name: 'Booking' }).getByRole('link')).toHaveText(['Find a room', 'Day view', 'Week view', 'Floor view', 'My bookings', 'Waitlist', 'Workshop seats']);
      await expect(page.getByRole('group', { name: 'Managing' }).getByRole('link')).toHaveText(['All bookings', 'Approvals', 'Admin', 'Reports', 'Audit log', 'Support inbox']);
      expect(await place(page)).toEqual({ beside: true, above: false, oneColumn: true, inView: true });
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    });
  }

  test('at 899 px it is above the page again', async ({ page, signIn }) => {
    await page.setViewportSize({ width: 899, height: 900 });
    await signIn('fran', '#/find');
    expect(await place(page)).toEqual({ beside: false, above: true, oneColumn: false, inView: true });
  });

  test('it stays in view while the page scrolls, and someone with nothing to manage has no such group', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    for (let hour = 8; hour < 20; hour += 1) await fran.book({ roomId: 'R-ATLAS', attendeeCount: 1, date: '2027-01-05', start: `${String(hour).padStart(2, '0')}:00`, end: `${String(hour).padStart(2, '0')}:30` });
    await page.setViewportSize({ width: 1280, height: 700 });
    await signIn('fran', '#/all');
    await expect(page.getByTestId('booking-row')).toHaveCount(12);
    await page.getByTestId('booking-row').last().scrollIntoViewIfNeeded();
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    await expect(page.getByTestId('nav-find')).toBeInViewport();
    await page.goto('about:blank');
    await signIn('ada', '#/find');
    await expect(page.getByTestId('nav').getByRole('group')).toHaveCount(2);
  });
});
