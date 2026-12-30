import type { Page } from '@playwright/test';
import { expect, settled, test, type ApiUser } from '../support/fixtures.ts';

// AUTH-10: an admin changes somebody's rights while that person has the app open. Nobody reloads anything here.
const give = async (fran: ApiUser, body: Record<string, unknown>, user = 'U-BO') => expect((await fran.json('PATCH', `/users/${user}`, body)).status).toBe(200);
const managing = (page: Page) => page.getByTestId('menu-manage').getByRole('link');

test('a permission that is given opens its menu entry, and one taken away closes it, without a reload', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('bo', '#/find');
  await expect(page.getByTestId('menu-manage')).toHaveCount(0);
  await give(fran, { permissions: ['rooms', 'reports'] });
  await page.getByTestId('nav-bookings').click();                                    // the next thing they do is enough
  await expect(managing(page)).toHaveText(['Admin', 'Reports']);
  await give(fran, { permissions: ['reports'] });
  await page.getByTestId('nav-week').click();
  await expect(managing(page)).toHaveText(['Reports']);
});

test('somebody who does nothing sees it within half a minute, and is told', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await page.clock.install();
  await signIn('bo', '#/find');
  await settled(page);
  await give(fran, { permissions: ['approvals'] });
  await expect(page.getByTestId('menu-manage')).toHaveCount(0);
  await page.clock.runFor(31_000);
  await expect(managing(page)).toHaveText(['Approvals']);
  await expect(page.getByTestId('toast')).toHaveText('What you may manage has changed. The menu is up to date.');
  await expect(page.getByTestId('unread-count')).toHaveText('1');
});

test('saving on a page that was just taken away stores nothing, closes the dialog and leaves the page', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await give(fran, { permissions: ['rooms'] });
  await signIn('bo', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await page.getByTestId('room-name').fill('Mine now');
  await give(fran, { permissions: [] });
  await page.getByTestId('room-dialog-submit').click();
  await expect(page.getByTestId('search-form')).toBeVisible();
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect(page.getByTestId('toast')).toHaveText('What you may manage has changed. The page you were on is no longer open to you.');
  await expect(page.getByTestId('menu-manage')).toHaveCount(0);
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body.name).toBe('Cedar');
});

test('losing one section of Admin leads to one that is left', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await give(fran, { permissions: ['rooms', 'closures'] });
  await signIn('bo', '#/admin?section=rooms');
  await expect(page.getByTestId('admin-room-row')).toHaveCount(9);
  await give(fran, { permissions: ['closures'] });
  await page.getByTestId('nav-admin').click();                                       // the same page again: asks the server
  await expect(page.getByTestId('admin-closures')).toHaveAttribute('aria-current', 'page');
  await expect(page.getByTestId('admin-rooms')).toHaveCount(0);
  await expect(page.getByTestId('new-closure')).toBeVisible();
});

test('becoming a facility admin, and no longer being one, changes the name line, the menu and the sections', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('bo', '#/find');
  await expect(page.getByTestId('current-user')).toHaveText('Bo Marsh · Employee');
  await give(fran, { role: 'admin' });
  await page.getByTestId('nav-bookings').click();
  await expect(page.getByTestId('current-user')).toHaveText('Bo Marsh · Facility admin');
  await expect(managing(page)).toHaveCount(6);
  await page.getByTestId('nav-admin').click();
  await page.getByTestId('admin-users').click();
  await expect(page.getByTestId('user-row')).toHaveCount(5);
  await give(fran, { role: 'employee' });
  await page.getByTestId('nav-help').click();
  await expect(page.getByTestId('current-user')).toHaveText('Bo Marsh · Employee');
  await expect(page.getByTestId('menu-manage')).toHaveCount(0);
  await page.goto('/#/admin?section=users');
  await expect(page.getByTestId('nav-find')).toHaveAttribute('aria-current', 'page');
});

test('a booking being typed is not lost, and can still be made', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await page.clock.install();
  await signIn('bo', '#/find');
  await page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('book-room').click();
  await page.getByTestId('book-meeting-title').fill('Half written');
  await give(fran, { permissions: ['reports'] });
  await page.clock.runFor(31_000);
  await expect(managing(page)).toHaveText(['Reports']);
  await expect(page.getByTestId('book-meeting-title')).toHaveValue('Half written');
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect.poll(async () => (await (await as('bo')).list({ mine: 'true' })).map((b) => b.title)).toEqual(['Half written']);
});

test('buttons follow too: who may now book for Ada can change her booking on the open page', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await (await as('ada')).book({ title: 'Planning', date: '2027-01-05', start: '10:00', end: '11:00', attendees: ['U-BO'] });
  await page.clock.install();
  await give(fran, { role: 'assistant' });
  await signIn('bo', '#/bookings');
  await expect(page.getByTestId('booking-row')).toHaveCount(1);
  await expect(page.getByTestId('edit-booking')).toHaveCount(0);
  await settled(page);
  await give(fran, { delegates: ['U-CY', 'U-BO'] }, 'U-ADA');
  await page.clock.runFor(31_000);
  await expect(page.getByTestId('edit-booking')).toHaveCount(1);
  await give(fran, { delegates: ['U-CY'] }, 'U-ADA');
  await page.clock.runFor(31_000);
  await expect(page.getByTestId('edit-booking')).toHaveCount(0);
  await expect(page.getByTestId('booking-row')).toHaveCount(1);
});

for (const [what, body] of [['deactivated', { active: false }], ['given a new password', { password: 'quite-new-pass' }]] as const) {
  test(`somebody who is ${what} is back at the sign-in page with the next thing they do, and nothing of theirs stays`, async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('bo', '#/find');
    await give(fran, body);
    await page.getByTestId('nav-bookings').click();
    await expect(page.getByTestId('signin-form')).toBeVisible();
    await expect(page.getByTestId('nav')).toBeHidden();
    await expect(page.getByTestId('current-user')).toBeHidden();
  });
}

test('a new name is not a change of rights: no message, the menu stays', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await give(fran, { permissions: ['rooms'] });
  await signIn('bo', '#/find');
  await give(fran, { displayName: 'Bo M.' });
  await page.getByTestId('nav-bookings').click();
  await expect(page.getByTestId('bookings-empty')).toBeVisible();
  await expect(managing(page)).toHaveText(['Admin']);
  await expect(page.getByTestId('toast')).toBeHidden();
});

for (const [page_, had, left, address, shows] of [
  ['#/admin?section=rooms', ['rooms', 'closures'], ['closures'], /#\/admin/, 'closure-list'],
  ['#/reports', ['reports'], [], /#\/find$/, 'search-form'],
  ['#/support', ['support', 'audit'], ['audit'], /#\/find$/, 'search-form'],
] as const) {
  test(`somebody just sitting on ${page_} when it is taken away is led off it`, async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await give(fran, { permissions: had });
    await page.clock.install();
    await signIn('bo', page_);
    await expect(page.getByTestId(`nav-${page_.slice(2).split('?')[0]}`)).toHaveAttribute('aria-current', 'page');
    await settled(page);                                                              // answers still on their way would bring the news too early
    await give(fran, { permissions: left });
    await page.clock.runFor(31_000);
    await expect(page.getByTestId('toast')).toHaveText('What you may manage has changed. The page you were on is no longer open to you.');
    await expect(page).toHaveURL(address);
    await expect(page.getByTestId(shows)).toBeVisible();
  });
}
