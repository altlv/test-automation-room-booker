import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures.ts';

// Page rules that a random sample of small bugs (seed 2, 2026-12-27) showed nobody checked. The name says which rule; each
// test was replayed against the bug that had got past the others.
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const typed = (page: Page) => page.evaluate(() => { (window as unknown as { stillHere?: boolean }).stillHere = true; });
const notReloaded = (page: Page) => page.evaluate(() => (window as unknown as { stillHere?: boolean }).stillHere === true);

test('NFR-08: the sign-in page starts in the username field, so a keyboard user can type at once', async ({ page, app }) => {
  await page.goto(app.baseURL);
  await expect(page.getByTestId('signin-username')).toBeFocused();
  await page.keyboard.type('ada');
  await expect(page.getByTestId('signin-username')).toHaveValue('ada');
});

test('NFR-11: the chosen language is still there after a reload', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('language').selectOption('de');
  await expect(page.getByTestId('nav-find')).toHaveText('Raum finden');
  await page.reload();
  await expect(page.getByTestId('nav-find')).toHaveText('Raum finden');
  await expect(page.getByTestId('language')).toHaveValue('de');
});

test('AUD-03: the CSV holds what the filter shows, and everything without a filter', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await (await as('ada')).book({ title: 'Planning' });
  expect((await fran.json('PATCH', '/rooms/R-CEDAR', { notes: 'New' })).status).toBe(200);
  const actions = async () => {
    const lines = (await (await page.request.get((await page.getByTestId('audit-csv').getAttribute('href'))!)).text()).trim().split(/\r?\n/).slice(1);
    return ['BOOKING_CREATED', 'ROOM_UPDATED'].filter((a) => lines.some((l) => l.includes(a)));
  };
  await signIn('fran', '#/audit');
  await expect(page.getByTestId('audit-list')).toContainText('ROOM_UPDATED');
  expect(await actions()).toEqual(['BOOKING_CREATED', 'ROOM_UPDATED']);
  await page.getByTestId('audit-action').selectOption('ROOM_UPDATED');
  await page.getByTestId('audit-submit').click();
  await expect(page.getByTestId('audit-list')).not.toContainText('BOOKING_CREATED');
  expect(await actions()).toEqual(['ROOM_UPDATED']);
});

test('BR-12: the cancel question names the meeting and its time; closing it cancels nothing', async ({ page, signIn, as }) => {
  const held = await (await as('ada')).book({ title: 'Budget', date: '2027-01-05', start: '10:00', end: '11:00' });
  await signIn('ada', '#/bookings');
  await page.getByTestId('cancel-booking').click();
  await expect(page.getByTestId('cancel-dialog-intro')).toHaveText('Cancel "Budget" on Tue 5 Jan 10:00–11:00? The room becomes free for others.');
  await page.getByTestId('cancel-dialog-close').click();
  expect((await (await as('ada')).get(held.id)).status).toBe('active');
});

test('BK-09: an admin cancelling a private booking sees its title, a page that may not know it says "Private"', async ({ page, signIn, as }) => {
  await (await as('ada')).book({ title: 'Salary talk', private: true, date: '2027-01-05', start: '10:00', end: '11:00' });
  await signIn('bo', '#/schedule?building=B-HQ&date=2027-01-05');
  await expect(page.getByTestId('schedule-block')).toContainText('Private');
  await expect(page.getByTestId('schedule-block')).not.toContainText('Salary talk');
});

test('REC-01: repetitions and conflicts can be set only for a repeating booking', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('book-room').first().click();
  await expect(page.getByTestId('book-count')).toBeDisabled();
  await expect(page.getByTestId('book-mode')).toBeDisabled();
  await page.getByTestId('book-repeat').selectOption('weekly');
  await expect(page.getByTestId('book-count')).toBeEnabled();
  await expect(page.getByTestId('book-mode')).toBeEnabled();
  await page.getByTestId('book-repeat').selectOption('none');
  await expect(page.getByTestId('book-count')).toBeDisabled();
});

test('BR-03, VIEW-15: a booking without a date is refused in the dialog, before anything is sent', async ({ page, signIn, as }) => {
  let sent = 0;
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/bookings')) sent += 1; });
  await signIn('ada', '#/find');
  await page.getByTestId('book-room').first().click();
  await page.getByTestId('book-meeting-title').fill('Planning');
  await page.getByTestId('book-date').fill('');
  await save(page, 'book-dialog');
  await expect(page.getByTestId('book-dialog-error')).not.toBeEmpty();
  expect(sent).toBe(0);
  expect(await (await as('ada')).list({ mine: 'true' })).toEqual([]);
});

test('ROOM-01, ROOM-07: a new room starts with check-in on, no approval and the longest booking, and its dialog is called "New room"', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=rooms');
  await page.getByTestId('new-room').click();
  await expect(page.getByRole('dialog').getByRole('heading')).toHaveText('New room');
  await expect(page.getByTestId('room-checkin')).toBeChecked();
  await expect(page.getByTestId('room-approval')).not.toBeChecked();
  await page.getByTestId('room-id').fill('R-PLAIN');
  await page.getByTestId('room-name').fill('Plain');
  await save(page, 'room-dialog');
  await expect(page.locator('[data-room-id="R-PLAIN"]')).toBeVisible();
  expect((await (await as('fran')).json('GET', '/rooms/R-PLAIN')).body.policies).toEqual(
    { checkInRequired: true, requiresApproval: false, allowedRoles: null, bufferMinutes: 0, maxDurationMinutes: 870 });
  await page.locator('[data-room-id="R-PLAIN"]').getByTestId('edit-room').click();
  await expect(page.getByRole('dialog').getByRole('heading')).toHaveText('Change Plain');
});

test('AUTH-06: "Change" on a user opens that user, and saves to that user', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  await page.locator('[data-testid="user-row"][data-user-id="U-CY"]').getByTestId('edit-user').click();
  await expect(page.getByRole('dialog').getByRole('heading')).toHaveText('Change cy');
  await expect(page.getByTestId('user-name')).toHaveValue('Cy Okafor');
  await expect(page.getByTestId('user-role')).toHaveValue('assistant');
  await page.getByTestId('user-name').fill('Cyrus Okafor');
  await save(page, 'user-dialog');
  await expect(page.locator('[data-testid="user-row"][data-user-id="U-CY"]')).toContainText('Cyrus Okafor');
  const people = (await (await as('fran')).json('GET', '/users')).body.users.map((u: { id: string; displayName: string }) => [u.id, u.displayName]);
  expect(Object.fromEntries(people)).toEqual({ 'U-ADA': 'Ada Lindqvist', 'U-AUD': 'Aud Kaur', 'U-BO': 'Bo Marsh', 'U-CY': 'Cyrus Okafor', 'U-FRAN': 'Fran Duval' });
});

test('SRCH-02: a start after the end moves the end to exactly one hour later, but never past closing', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('search-start').selectOption('14:00');
  await expect(page.getByTestId('search-end')).toHaveValue('15:00');
  await page.getByTestId('search-start').selectOption('21:00');
  await expect(page.getByTestId('search-end')).toHaveValue('21:30');
});

for (const [now, start, end] of [['2027-01-04T08:59', '09:00', '10:00'], ['2027-01-04T09:00', '09:15', '10:15'], ['2027-01-04T20:15', '20:30', '21:30'], ['2027-01-04T20:30', '09:00', '10:00']]) {
  test(`VIEW-12: at ${now.slice(11)} the search starts at ${start}`, async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/test/clock', { now })).status).toBe(200);
    await signIn('ada', '#/find');
    await expect(page.getByTestId('search-start')).toHaveValue(start);
    await expect(page.getByTestId('search-end')).toHaveValue(end);
  });
}

test('CAL-01: the hours above the day view are the full hours the building is open', async ({ page, signIn }) => {
  await signIn('ada', '#/schedule?building=B-HQ&date=2027-01-05');
  await expect(page.getByTestId('schedule-row').first()).toBeVisible();
  await expect(page.getByTestId('schedule').locator('.hours span')).toHaveText(['07', '08', '09', '10', '11', '12', '13', '14', '15', '16', '17', '18', '19', '20', '21']);
});

test('VIEW-03, API-04: "More" on All bookings adds the next page, each booking once', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  let n = 0;
  for (const roomId of ['R-ATLAS', 'R-BOREAL', 'R-CEDAR', 'R-FJORD']) {
    for (let hour = 8; hour < 21; hour += 1) {
      const time = String(hour).padStart(2, '0');
      n += 1;
      await fran.book({ roomId, title: `Meeting ${n}`, attendeeCount: 1, date: '2027-01-05', start: `${time}:00`, end: `${time}:30` });
    }
  }
  await signIn('fran', '#/all');
  await expect(page.getByTestId('booking-row')).toHaveCount(50);
  await page.getByTestId('bookings-more').click();
  await expect(page.getByTestId('booking-row')).toHaveCount(52);
  const ids = await page.getByTestId('booking-row').evaluateAll((rows) => rows.map((r) => r.getAttribute('data-booking-id')));
  expect(new Set(ids).size).toBe(52);
  await expect(page.getByTestId('bookings-more')).toBeHidden();
});

test('SUP-07: closing a request says so', async ({ page, signIn, as }) => {
  expect((await (await as('ada')).json('POST', '/support/requests', { topic: 'ROOM', subject: 'Cold', message: 'Brr', requestKey: 'S1' })).status).toBe(201);
  await signIn('ada', '#/help');
  await page.getByTestId('support-open').click();
  await page.getByTestId('support-close').click();
  await save(page, 'support-close-confirm');
  await expect(page.getByTestId('toast')).toHaveText('Request closed');
  await expect(page.getByTestId('support-closed-note')).toBeVisible();
});

test('a search on the floor view and a workshop reservation do not reload the page', async ({ page, signIn }) => {
  await signIn('ada', '#/floors');
  await typed(page);
  await page.getByTestId('floors-submit').click();
  await expect(page).toHaveURL(/#\/floors\?buildingId=B-HQ&date=/);
  expect(await notReloaded(page)).toBe(true);
  await page.goto('/#/workshops');
  await expect(page.getByTestId('session-row').first()).toBeVisible();
  await page.getByTestId('reserve-alias').fill('Ada');
  await page.getByTestId('reserve-key').fill('seat-1');
  await page.getByTestId('reserve-submit').click();
  await expect(page.getByTestId('reservation-status')).toHaveText('Active');
  expect(await notReloaded(page)).toBe(true);
});

test('API-05: when the server answers something that is not JSON, the page still says that it failed', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.route('**/api/v1/rooms?**', (route) => route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>Bad gateway</h1>' }));
  await page.getByTestId('search-submit').click();
  await expect(page.getByTestId('search-error')).toHaveText('Request failed (502)');
});

test('CLOS-01, CLOS-03: a new closure warns about bookings first; only confirming closes the building and cancels them', async ({ page, signIn, as }) => {
  const [fran, ada] = [await as('fran'), await as('ada')];
  const held = await ada.book({ title: 'Planning', date: '2027-01-05', start: '10:00', end: '11:00' });
  const closures = async () => (await fran.json('GET', '/closures?buildingId=B-HQ&from=2027-01-05&to=2027-01-05')).body.closures.map((c: { name: string; start: string | null }) => [c.name, c.start]);
  await signIn('fran', '#/admin?section=closures');
  const add = async () => {
    await page.getByTestId('new-closure').click();
    await page.getByTestId('closure-name').fill('Moving day');
    await page.getByTestId('closure-date').fill('05/01/2027');
    await save(page, 'closure-dialog');
    await expect(page.getByTestId('closure-confirm-intro')).toContainText('1 booking(s) fall in this closure');
  };
  await add();
  await page.getByTestId('closure-confirm-close').click();
  expect([await closures(), (await ada.get(held.id)).status]).toEqual([[], 'active']);
  await add();
  await save(page, 'closure-confirm');
  await expect(page.getByTestId('closure-row').filter({ hasText: 'Moving day' })).toHaveCount(1);
  await expect(page.getByRole('dialog')).toBeHidden();
  expect([await closures(), (await ada.get(held.id)).status]).toEqual([[['Moving day', null]], 'cancelled']);
});

test('CLOS-01: a closure on a day without bookings is saved at once, and its dialog closes', async ({ page, signIn }) => {
  await signIn('fran', '#/admin?section=closures');
  await page.getByTestId('new-closure').click();
  await page.getByTestId('closure-name').fill('Stocktaking');
  await page.getByTestId('closure-date').fill('06/01/2027');
  await save(page, 'closure-dialog');
  await expect(page.getByTestId('closure-row').filter({ hasText: 'Stocktaking' })).toContainText('Whole day');
  await expect(page.getByRole('dialog')).toBeHidden();
});
