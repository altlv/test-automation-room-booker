import type { Page } from '@playwright/test';
import { expect, test, type ApiUser } from '../support/fixtures.ts';

// ROOM-10 (active from/to), ROOM-11 (available for booking) and BR-26 as people meet them on the pages. After every
// action the test asks the server, so a page that only says "Saved" fails.
const TUESDAY = '2027-01-05';
const THURSDAY = '2027-01-07';
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const adminRow = (page: Page, id: string) => page.locator(`[data-testid="admin-room-row"][data-room-id="${id}"]`);
const foundRow = (page: Page, id: string) => page.locator(`[data-testid="room-row"][data-room-id="${id}"]`);
const room = async (user: ApiUser, id: string) => (await user.json('GET', `/rooms/${id}`)).body;
const book = async (user: ApiUser, date: string, key: string, roomId = 'R-CEDAR') => {
  const made = await user.json('POST', '/bookings', { roomId, title: 'Planning', attendeeCount: 2, date, start: '10:00', end: '11:00', requestKey: key });
  expect(made.status).toBe(201);
  return made.body;
};

test('ROOM-10: an admin sets the dates; search, day view and week view say when the room cannot be booked', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('fran', '#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await expect(page.getByTestId('room-active-from')).toHaveValue('');
  await page.getByTestId('room-active-from').fill('06/01/2027');
  await page.getByTestId('room-active-to').fill('29/01/2027');
  await save(page, 'room-dialog');
  await expect(adminRow(page, 'R-CEDAR').getByTestId('room-dates')).toHaveText('Can be booked from 06/01/2027 to 29/01/2027');
  expect(await room(fran, 'R-CEDAR')).toMatchObject({ activeFrom: '2027-01-06', activeTo: '2027-01-29', bookable: true, active: true });

  await page.goto('about:blank');
  await signIn('ada', '#/find');
  await page.getByTestId('search-date').fill('05/01/2027');
  await page.getByTestId('search-submit').click();
  await expect(foundRow(page, 'R-CEDAR').getByTestId('room-status')).toHaveText('Not available on this date');
  await expect(foundRow(page, 'R-CEDAR').getByTestId('room-dates')).toHaveText('Can be booked from 06/01/2027 to 29/01/2027');
  await expect(foundRow(page, 'R-CEDAR').getByRole('button')).toHaveCount(0);                 // neither Book nor Join waitlist
  await page.getByTestId('search-date').fill('06/01/2027');
  await page.getByTestId('search-submit').click();
  await expect(foundRow(page, 'R-CEDAR').getByTestId('room-status')).toHaveText('Free');       // the first day counts

  await page.goto(`#/schedule?building=B-HQ&date=${TUESDAY}`);
  const day = page.locator('[data-testid="schedule-row"][data-room-id="R-CEDAR"]');
  await expect(day.getByTestId('schedule-unavailable')).toHaveText('Not available on this date');
  await expect(day.getByTestId('schedule-free')).toHaveCount(0);
  await page.goto(`#/week?room=R-CEDAR&date=${TUESDAY}`);
  await expect(page.locator(`[data-testid="week-day"][data-date="${TUESDAY}"]`).getByTestId('week-unavailable')).toHaveText('Not available on this date');
  await expect(page.locator('[data-testid="week-day"][data-date="2027-01-06"]').getByTestId('week-unavailable')).toHaveCount(0);
});

test('ROOM-10: shorter dates name the bookings first; closing the question changes nothing, confirming moves them', async ({ page, signIn, as }) => {
  const [fran, ada] = [await as('fran'), await as('ada')];
  const inside = await book(ada, TUESDAY, 'in');
  const outside = await book(ada, THURSDAY, 'out');
  const statuses = async () => Promise.all([inside, outside].map(async (b) => (await fran.json('GET', `/bookings/${b.id}`)).body.status));
  await signIn('fran', '#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await page.getByTestId('room-active-to').fill('06/01/2027');
  await save(page, 'room-dialog');
  await expect(page.getByTestId('dates-confirm-intro')).toHaveText('1 booking(s) fall outside these dates: Thu 7 Jan 10:00–11:00. Confirmed ones move to the best free room; the others are cancelled. Everybody is told.');
  await page.getByTestId('dates-confirm-close').click();
  expect(await statuses()).toEqual(['active', 'active']);
  expect((await room(fran, 'R-CEDAR')).activeTo).toBeNull();

  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await page.getByTestId('room-active-to').fill('06/01/2027');
  await save(page, 'room-dialog');
  await save(page, 'dates-confirm');
  await expect(adminRow(page, 'R-CEDAR').getByTestId('room-dates')).toHaveText('Can be booked until 06/01/2027');
  await expect(page.getByTestId('toast')).toHaveText('Saved; 1 booking(s) moved, 0 cancelled');
  expect((await ada.list({ mine: 'true', from: TUESDAY })).map((b) => [b.date, b.roomId, b.status])).toEqual([[TUESDAY, 'R-CEDAR', 'active'], ['2027-01-07', 'R-EMBER', 'active']]);
});

test('ROOM-11: switching off "Available for booking" stops new bookings, moves old ones, and can be filtered and undone', async ({ page, signIn, as }) => {
  const [fran, ada] = [await as('fran'), await as('ada')];
  const held = await book(ada, TUESDAY, 'held');
  await signIn('fran', '#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await expect(page.getByTestId('room-bookable')).toBeChecked();
  await page.getByTestId('room-bookable').uncheck();
  await save(page, 'room-dialog');
  await save(page, 'off-confirm');
  await expect(adminRow(page, 'R-CEDAR').getByTestId('room-not-bookable')).toHaveText('Not available for booking from 04/01/2027 08:00');
  expect(await room(fran, 'R-CEDAR')).toMatchObject({ bookable: false, active: true });
  expect((await ada.json('GET', `/bookings/${held.id}`)).body).toMatchObject({ status: 'active', roomId: 'R-EMBER' });

  await page.getByTestId('admin-room-filter-bookable').selectOption('no');
  await expect(page.getByTestId('admin-room-row')).toHaveCount(1);
  await expect(page.getByTestId('admin-room-count')).toHaveText('Showing 1 of 9');

  await page.goto(`#/schedule?building=B-HQ&date=${TUESDAY}`);
  const day = page.locator('[data-testid="schedule-row"][data-room-id="R-CEDAR"]');
  await expect(day.getByTestId('schedule-unavailable')).toHaveText('Not available for booking');
  await expect(day.getByTestId('schedule-block')).toHaveCount(0);                             // Ada's booking moved
  await expect(day.getByTestId('schedule-free')).toHaveCount(0);

  await page.goto('#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await expect(page.getByTestId('room-bookable')).not.toBeChecked();
  await page.getByTestId('room-bookable').check();
  await save(page, 'room-dialog');
  await expect(page.getByTestId('admin-room-count')).toHaveText('Showing 0 of 9');            // the filter still says "No"
  expect((await room(fran, 'R-CEDAR')).bookable).toBe(true);
});

test('ROOM-10, ROOM-11: a new room can start with dates and switched off', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=rooms');
  await page.getByTestId('new-room').click();
  await page.getByTestId('room-id').fill('R-SOON');
  await page.getByTestId('room-name').fill('Soon');
  await page.getByTestId('room-active-from').fill('01/02/2027');
  await page.getByTestId('room-bookable').uncheck();
  await save(page, 'room-dialog');
  await expect(adminRow(page, 'R-SOON').getByTestId('room-dates')).toHaveText('Can be booked from 01/02/2027');
  expect(await room(await as('fran'), 'R-SOON')).toMatchObject({ activeFrom: '2027-02-01', activeTo: null, bookable: false });
});

test('ROOM-07: the rooms list states a shorter limit in words', async ({ page, signIn }) => {
  await signIn('fran', '#/admin?section=rooms');
  await expect(adminRow(page, 'R-KILN').getByRole('cell', { name: 'max 2 h', exact: true })).toBeVisible();
});

test('BR-26: the page offers the waitlist for a booked room, but not for one under maintenance', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await book(await as('bo'), TUESDAY, 'taken');
  expect((await fran.json('POST', '/rooms/R-BOREAL/maintenance', { date: TUESDAY, start: '10:00', end: '11:00', reason: 'Paint' })).status).toBe(201);
  await signIn('ada', '#/find');
  await page.getByTestId('search-date').fill('05/01/2027');
  await page.getByTestId('search-start').selectOption('10:00');
  await page.getByTestId('search-end').selectOption('11:00');
  await page.getByTestId('search-submit').click();
  await expect(foundRow(page, 'R-BOREAL').getByTestId('room-status')).toHaveText('Maintenance');
  await expect(foundRow(page, 'R-BOREAL').getByTestId('join-waitlist')).toHaveCount(0);
  await foundRow(page, 'R-CEDAR').getByTestId('join-waitlist').click();
  await expect.poll(async () => (await (await as('ada')).json('GET', '/me/waitlist')).body.entries.map((e: { roomName: string; status: string }) => [e.roomName, e.status])).toEqual([['Cedar', 'waiting']]);
});
