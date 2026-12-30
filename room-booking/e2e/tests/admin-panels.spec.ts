import type { Page } from '@playwright/test';
import { expect, test, type ApiUser } from '../support/fixtures.ts';

// The product owner's decisions of 2026-12-27, as people meet them on the pages: ROOM-01, ROOM-07, ROOM-09, BR-24, BR-25,
// AUD-01, VIEW-16. After every action the test asks the server, so a page that only says "Saved" fails.
const TUESDAY = '2027-01-05';
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const count = (page: Page, list: string) => page.getByTestId(`${list}-count`);
const floorRow = (page: Page, key: string) => page.locator(`[data-testid="floor-row"][data-floor="${key}"]`);
const floors = async (user: ApiUser) => (await user.json('GET', '/floors?includeRemoved=true')).body.floors as { buildingId: string; id: number; name: string; active: boolean }[];
const room = async (user: ApiUser, id: string) => (await user.json('GET', `/rooms/${id}`)).body;

test.describe('Floors and rooms', () => {
  test('ROOM-09, ROOM-01: an admin adds a floor, puts a new room on it, and everyone finds the room with its details', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('fran', '#/admin?section=floors');
    await page.getByTestId('new-floor').click();
    await page.getByTestId('floor-building').selectOption('B-WEST');
    await page.getByTestId('floor-id').fill('2');
    await page.getByTestId('floor-name').fill('Loft');
    await save(page, 'floor-dialog');
    await expect(floorRow(page, 'B-WEST/2')).toContainText('Loft');

    await page.getByTestId('admin-rooms').click();
    await page.getByTestId('new-room').click();
    await expect(page.getByTestId('room-floor').getByRole('option')).toHaveText(['1 · Quayside', '2 · Workshops', '3 · Events', '4 · Roof terrace']);
    await page.getByTestId('room-building').selectOption('B-WEST');                       // only this building's floors can be chosen
    await expect(page.getByTestId('room-floor').getByRole('option')).toHaveText(['0 · Ground floor', '1 · Lab', '2 · Loft']);
    await page.getByTestId('room-id').fill('R-NEST');
    await page.getByTestId('room-name').fill('Nest');
    await page.getByTestId('room-floor').selectOption('2');
    await page.getByTestId('room-capacity').fill('5');
    await page.getByTestId('room-size').fill('17');
    await page.getByTestId('room-notes-field').fill('Low ceiling <b>');
    await save(page, 'room-dialog');
    await expect(page.locator('[data-room-id="R-NEST"]')).toBeVisible();
    expect(await room(fran, 'R-NEST')).toMatchObject({ buildingId: 'B-WEST', floor: 2, floorName: 'Loft', capacity: 5, sizeM2: 17, notes: 'Low ceiling <b>',
      policies: { checkInRequired: true, requiresApproval: false, maxDurationMinutes: 870 } });

    await page.goto('about:blank');
    await signIn('ada', '#/find');
    await page.getByTestId('search-building').selectOption('B-WEST');
    await page.getByTestId('search-submit').click();
    const found = page.locator('[data-testid="room-row"][data-room-id="R-NEST"]');
    await expect(found).toContainText('floor 2 (Loft) · 17 m²');
    await expect(found.getByTestId('room-notes')).toHaveText('Low ceiling <b>');
  });

  test('ROOM-09: a floor with rooms stays; an empty one can be renamed, removed, shown again and restored', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    const stored = async (id: number) => (await floors(fran)).find((f) => f.buildingId === 'B-HQ' && f.id === id);
    await signIn('fran', '#/admin?section=floors');
    await floorRow(page, 'B-HQ/3').getByTestId('remove-floor').click();
    await expect(page.getByTestId('admin-error')).toHaveText('Move these rooms to another floor first: Ember');
    expect(await stored(3)).toMatchObject({ active: true });

    await floorRow(page, 'B-HQ/4').getByTestId('edit-floor').click();
    await page.getByTestId('floor-name').fill('Sky lounge');
    await save(page, 'floor-dialog');
    await expect(floorRow(page, 'B-HQ/4')).toContainText('Sky lounge');
    await floorRow(page, 'B-HQ/4').getByTestId('remove-floor').click();
    await expect(floorRow(page, 'B-HQ/4')).toHaveCount(0);
    expect(await stored(4)).toMatchObject({ name: 'Sky lounge', active: false });

    await page.getByTestId('floor-filter-removed').check();
    await expect(floorRow(page, 'B-HQ/4').getByTestId('entry-status')).toHaveText('Removed');
    await floorRow(page, 'B-HQ/4').getByTestId('restore-floor').click();
    await expect(floorRow(page, 'B-HQ/4').getByTestId('entry-status')).toHaveText('Active');
    expect(await stored(4)).toMatchObject({ active: true });
  });

  test('ROOM-01, ROOM-05: changing a room keeps what was not touched; out of service and back', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    const before = await room(fran, 'R-CEDAR');
    await signIn('fran', '#/admin?section=rooms');
    const cedar = page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]');
    await cedar.getByTestId('edit-room').click();
    await page.getByTestId('room-notes-field').fill('New chairs.');
    await save(page, 'room-dialog');
    await expect(cedar).toContainText('New chairs.');
    expect(await room(fran, 'R-CEDAR')).toEqual({ ...before, notes: 'New chairs.' });
    await cedar.getByTestId('deactivate-room').click();
    await save(page, 'deactivate-confirm');
    await expect(cedar.getByTestId('entry-status')).toHaveText('Inactive');
    expect((await room(fran, 'R-CEDAR')).active).toBe(false);
    await cedar.getByTestId('activate-room').click();
    await expect(cedar.getByTestId('entry-status')).toHaveText('Active');
    expect((await room(fran, 'R-CEDAR')).active).toBe(true);
  });

  test('ROOM-07: a room can be booked for the whole day from the page, and nothing is offered outside 07:00-21:30', async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await expect(page.getByTestId('search-start').getByRole('option').first()).toHaveText('07:00');
    await expect(page.getByTestId('search-end').getByRole('option').last()).toHaveText('21:30');
    await page.getByTestId('search-date').fill('05/01/2027');
    await page.getByTestId('search-start').selectOption('07:00');
    await page.getByTestId('search-end').selectOption('21:30');
    await page.getByTestId('search-submit').click();
    await page.locator('[data-testid="room-row"][data-room-id="R-BOREAL"]').getByTestId('book-room').click();
    await page.getByTestId('book-meeting-title').fill('Off-site');
    await save(page, 'book-dialog');
    await expect(page.getByTestId('toast')).toHaveText('Booked Boreal 07:00–21:30');
    expect((await (await as('ada')).list({ mine: 'true' })).map((b) => [b.date, b.start, b.end, b.status])).toEqual([[TUESDAY, '07:00', '21:30', 'active']]);
    await page.getByTestId('find-time-toggle').click();
    await expect(page.getByTestId('ft-duration').getByRole('option')).toHaveCount(58);                     // every quarter hour up to 14 h 30
    await expect(page.getByTestId('ft-duration').getByRole('option').last()).toHaveText('14 h 30 min');
  });
});

test.describe('BR-24: the original booker', () => {
  test('is named on the booking, and can cancel it but not change it once they no longer act for the organizer', async ({ page, signIn, as }) => {
    const [ada, cy, fran] = [await as('ada'), await as('cy'), await as('fran')];
    const made = await cy.book({ organizerId: 'U-ADA', title: 'For Ada', date: TUESDAY });
    expect((await fran.json('PATCH', '/users/U-ADA', { delegates: [] })).status).toBe(200);
    await signIn('ada', '#/bookings');
    await expect(page.getByTestId('booked-by')).toHaveText('Booked by Cy Okafor');
    await page.goto(`/#/schedule?building=B-HQ&date=${TUESDAY}`);
    const name = page.getByTestId('schedule-organizer');                                                 // readable, not only in the page's text
    await expect(name).toHaveText('Ada Lindqvist');
    await expect(page.getByTestId('schedule-booker')).toHaveText('Booked by Cy Okafor');                 // for screen readers
    await expect(page.getByTestId('schedule-block')).toHaveAttribute('title', /\(Ada Lindqvist\)\. Booked by Cy Okafor$/);
    await expect.poll(() => name.evaluate((e) => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight + 1), 'the whole name fits in a one-hour booking').toBe(true);
    await page.goto('about:blank');
    await signIn('cy', '#/bookings');
    const row = page.locator(`[data-booking-id="${made.id}"]`);
    await expect(row.getByTestId('cancel-booking')).toBeVisible();
    await expect(row.getByTestId('edit-booking')).toHaveCount(0);
    await row.getByTestId('cancel-booking').click();
    await save(page, 'cancel-dialog');
    await expect(page.getByTestId('toast')).toContainText('Cancelled');
    expect((await ada.get(made.id)).status).toBe('cancelled');
  });

  test('can end it sooner once it has started, also without check-in', async ({ page, signIn, as }) => {
    const [ada, cy] = [await as('ada'), await as('cy')];
    const made = await cy.book({ organizerId: 'U-ADA', start: '10:00', end: '12:00' });
    await signIn('cy', '#/bookings');
    await expect(page.getByTestId('cancel-booking')).toBeVisible();
    await expect(page.getByTestId('end-early')).toHaveCount(0);                                         // not started: cancel instead
    expect((await cy.json('POST', '/test/clock', { now: '2027-01-04T10:20' })).status).toBe(200);
    await page.reload();
    await expect(page.getByTestId('cancel-booking')).toHaveCount(0);
    await page.getByTestId('end-early').click();
    await expect(page.getByTestId('toast')).toHaveText('Meeting ended; room free from 10:30');
    expect(await ada.get(made.id)).toMatchObject({ end: '10:30', originalEnd: '12:00' });
  });
});

test.describe('BR-25: the waitlist, managed by an admin', () => {
  const slot = { roomId: 'R-CEDAR', date: TUESDAY, start: '10:00', end: '11:00' };
  const entries = async (fran: ApiUser) => (await fran.json('GET', '/waitlist')).body.entries.map((e: any) => [e.date, e.start, e.end, e.contactName, e.status]);

  test('shows date, time and contact person; add, change and remove are stored', async ({ page, signIn, as }) => {
    const [bo, cy, fran] = [await as('bo'), await as('cy'), await as('fran')];
    await cy.book({ date: TUESDAY, start: '10:00', end: '12:00' });
    expect((await bo.json('POST', '/waitlist', slot)).status).toBe(201);
    await signIn('fran', '#/admin?section=waitlist');
    const rows = page.getByTestId('wait-row');
    await expect(rows.getByRole('cell').filter({ hasText: /\S/ })).toHaveText(['Cedar', 'Tue 5 Jan', '10:00–11:00', 'Bo Marsh', 'Waiting', /Change/]);

    await page.getByTestId('edit-wait').click();
    await page.getByTestId('wait-end').selectOption('11:30');
    await page.getByTestId('wait-contact').selectOption('U-ADA');
    await save(page, 'wait-dialog');
    await expect(rows).toContainText('Ada Lindqvist');
    expect(await entries(fran)).toEqual([[TUESDAY, '10:00', '11:30', 'Ada Lindqvist', 'waiting']]);

    await page.getByTestId('new-wait').click();
    await page.getByTestId('wait-room').selectOption('R-CEDAR');
    await page.getByTestId('wait-date').fill('05/01/2027');
    await page.getByTestId('wait-start').selectOption('11:00');
    await page.getByTestId('wait-end').selectOption('12:00');
    await page.getByTestId('wait-contact').selectOption('U-BO');
    await save(page, 'wait-dialog');
    await expect(rows).toHaveCount(2);

    await rows.filter({ hasText: 'Ada Lindqvist' }).getByTestId('remove-wait').click();
    await expect(page.getByTestId('remove-wait-confirm-intro')).toHaveText('Take Ada Lindqvist off the waitlist for Cedar? They are told.');
    await page.getByTestId('remove-wait-confirm-close').click();                                         // changed my mind: nothing happens
    expect((await entries(fran)).map((e: string[]) => e[4])).toEqual(['waiting', 'waiting']);
    await rows.filter({ hasText: 'Ada Lindqvist' }).getByTestId('remove-wait').click();
    await save(page, 'remove-wait-confirm');
    await expect(rows).toHaveCount(1);
    expect(await entries(fran)).toEqual([[TUESDAY, '10:00', '11:30', 'Ada Lindqvist', 'left'], [TUESDAY, '11:00', '12:00', 'Bo Marsh', 'waiting']]);
    await page.goto('about:blank');
    await signIn('bo', '#/waitlist');
    await expect(page.getByTestId('waitlist-contact').last()).toHaveText('Contact person: Bo Marsh');
  });
});

test.describe('VIEW-16: every admin list says how many entries it shows and how many exist', () => {
  test('floors, rooms, closures, users and waitlist follow their filters', async ({ page, signIn, as }) => {
    const [bo, cy, fran] = [await as('bo'), await as('cy'), await as('fran')];
    await cy.book();
    expect((await bo.json('POST', '/waitlist', { roomId: 'R-CEDAR', date: '2027-01-04', start: '09:00', end: '10:00' })).status).toBe(201);
    expect((await fran.json('PATCH', '/buildings/B-HQ/floors/4', { active: false })).status).toBe(200);
    expect((await fran.json('POST', '/rooms/R-DUNE/deactivate')).status).toBe(200);
    // Seeded: 8 floors, 9 rooms, 5 users; 5 holidays x 3 buildings x 2 years, of which New Year's Day 2027 is past.
    const LISTS: [string, string, string, string, string, string][] = [
      ['floors', 'floor', 'Showing 7 of 8', 'building', 'B-HQ', 'Showing 3 of 8'],
      ['rooms', 'admin-room', 'Showing 9 of 9', 'status', 'inactive', 'Showing 1 of 9'],
      ['closures', 'closure', 'Showing 27 of 30', 'building', 'B-WEST', 'Showing 9 of 30'],
      ['users', 'user', 'Showing 5 of 5', 'role', 'employee', 'Showing 2 of 5'],
      ['waitlist', 'wait', 'Showing 1 of 1', 'contact', 'U-ADA', 'Showing 0 of 1'],
    ];
    await signIn('fran', '#/admin');
    for (const [section, list, all, filter, value, filtered] of LISTS) {
      await page.getByTestId(`admin-${section}`).click();
      await expect(count(page, list)).toHaveText(all);
      await page.getByTestId(`${list}-filter-${filter}`).selectOption(value);
      await expect(count(page, list)).toHaveText(filtered);
      const shown = Number(/Showing (\d+)/.exec(filtered)![1]);
      await expect(page.getByTestId(`${list}-row`)).toHaveCount(shown);                                  // the number is what is on the page
    }
  });

  test('bookings, approvals, support and audit: shown, matching and existing', async ({ page, signIn, as }) => {
    const [ada, fran] = [await as('ada'), await as('fran')];
    for (let n = 0; n < 51; n += 1) {                                                                     // one more than a page
      const at = (m: number) => `${String(9 + Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
      await fran.book({ title: `M ${n}`, start: at((n % 48) * 15), end: at((n % 48) * 15 + 15), roomId: n < 48 ? 'R-CEDAR' : 'R-BOREAL' });
    }
    await ada.cancel((await ada.book({ roomId: 'R-ATLAS' })).id);
    await signIn('fran', '#/all');
    await expect(page.getByTestId('all-total')).toHaveText('Showing 50 of 51 that match the filter (52 in total)');
    await page.getByTestId('bookings-more').click();
    await expect(page.getByTestId('all-total')).toHaveText('Showing 51 of 52');
    await expect(page.getByTestId('booking-row')).toHaveCount(51);
    expect(new Set(await page.getByTestId('booking-row').evaluateAll((rows) => rows.map((r) => (r as HTMLElement).dataset.bookingId))).size).toBe(51);
    await page.goto('/#/approvals');
    await expect(page.getByTestId('approvals-count')).toHaveText('Showing 0 of 0');
    const ask = async (topic: string) => (await ada.json('POST', '/support/requests', { topic, subject: topic, message: 'x', requestKey: topic })).body.id;
    await ask('ROOM');
    expect((await fran.json('POST', `/support/requests/${await ask('OTHER')}/close`, {})).status).toBe(200);
    await page.goto('/#/support');
    await expect(page.getByTestId('support-count')).toHaveText('Showing 1 of 2');
    await page.getByTestId('support-show-closed').check();
    await expect(page.getByTestId('support-count')).toHaveText('Showing 2 of 2');
    await page.goto('/#/audit?action=BOOKING_CANCELLED');
    const total = (await fran.json('GET', '/audit?limit=1')).body.total;
    await expect(page.getByTestId('audit-count')).toHaveText(`Showing 1 of ${total}`);
  });
});

test('AUD-01: the audit page tells who issued a key, when, signed in how, in which request, and what the key is', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('ada', '#/settings');
  const answered = page.waitForResponse((r) => r.url().endsWith('/me/tokens') && r.request().method() === 'POST');
  await page.getByTestId('new-token').click();
  await page.getByTestId('token-name').fill('nightly script');
  await save(page, 'token-dialog');
  const response = await answered;
  const { id, token } = await response.json();
  await page.goto('about:blank');
  await signIn('fran', '#/audit?entity=api_token');
  const entry = page.getByTestId('audit-row').filter({ hasText: id });
  await expect(entry).toContainText('TOKEN_CREATED');
  await expect(entry).toContainText('4 Jan 2027, 08:00');
  await entry.getByTestId('audit-show').click();
  const details = entry.getByTestId('audit-details');
  for (const fact of ['Ada Lindqvist (U-ADA)', 'Signed in with: a browser session', `Request ID: ${response.headers()['x-request-id']}`, 'name: "nightly script"', 'role: "employee"', `tokenId: "${id}"`]) {
    await expect(details).toContainText(fact);
  }
  await expect(page.locator('body')).not.toContainText(token);
  expect((await fran.json('GET', '/audit?entity=api_token')).body.total).toBe(1);
});
