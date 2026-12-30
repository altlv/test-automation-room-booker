import type { Page } from '@playwright/test';
import { expect, settled, test } from '../support/fixtures.ts';

// What an attendee does on the pages, checked against the requirement named in each title: the page, and what the
// server stored, must both agree with it.
const MONDAY = '2027-01-04', TUESDAY = '2027-01-05';
const day = (date: string) => `#/schedule?building=B-HQ&date=${date}`;
const track = (page: Page, room: string) => page.locator(`[data-testid="schedule-row"][data-room-id="${room}"]`);
const titles = (page: Page) => page.getByTestId('booking-row').locator('td:nth-child(3)');

test.describe('Day view', () => {
  test('CAL-01: previous and next move exactly one day', async ({ page, signIn }) => {
    await signIn('ada', day('2027-01-06'));
    await page.getByTestId('schedule-prev').click();
    await expect(page.getByTestId('schedule-date')).toHaveValue('05/01/2027');
    await page.getByTestId('schedule-next').click();
    await expect(page.getByTestId('schedule-date')).toHaveValue('06/01/2027');
    await page.getByTestId('schedule-next').click();
    await expect(page.getByTestId('schedule-date')).toHaveValue('07/01/2027');
  });

  test('CAL-01: a booking sits under its hour, and the hour lines follow the opening hours', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ start: '14:00', end: '15:00' });
    await signIn('ada', day(MONDAY));
    const [block, label] = [await page.getByTestId('schedule-block').boundingBox(), await page.locator('.hours span', { hasText: '14' }).boundingBox()];
    expect(Math.abs(block!.x - (label!.x + label!.width / 2))).toBeLessThan(2);
    const line = await page.locator('.track').first().evaluate((e) => parseFloat(getComputedStyle(e).getPropertyValue('--hour')));
    expect(line).toBeCloseTo(100 / 14.5, 3);                                                            // 07:00-21:30
  });

  test('CLOS-01: only a closed day is called closed, and a public holiday is named', async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/buildings/B-HQ/closures', { name: 'Fire drill', date: TUESDAY, start: '12:00', end: '13:00' })).status).toBe(201);
    const closed = page.getByTestId('schedule-closed');
    for (const [date, message] of [[MONDAY, []], [TUESDAY, []], ['2027-01-09', ['The building is closed this day.']],
      ['2027-03-26', ['The building is closed: Founders\' Day']]] as [string, string[]][]) {
      await signIn('ada', day(date));
      await expect(track(page, 'R-CEDAR')).toBeVisible();
      await expect(closed).toHaveText(message);
      await page.goto('about:blank');
    }
  });

  test('CAL-02: near closing time the dialog offers the last half hour of the free area', async ({ page, signIn }) => {
    await signIn('ada', day(TUESDAY));
    const free = track(page, 'R-CEDAR').getByTestId('schedule-free');
    const box = (await free.boundingBox())!;
    await free.click({ position: { x: (box.width * (14 * 60 + 20)) / (14.5 * 60), y: box.height / 2 } });     // 21:20 of 07:00-21:30
    await expect(page.getByTestId('book-start')).toHaveValue('21:00');
    await expect(page.getByTestId('book-end')).toHaveValue('21:30');
  });
});

test.describe('My bookings', () => {
  test('CAL-04: a meeting later today is upcoming, not past; one that has ended is past, not upcoming', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const early = await ada.book({ title: 'Ended at ten', start: '09:00', end: '10:00' });
    await ada.book({ title: 'This afternoon', start: '15:00', end: '16:00' });
    await ada.book({ title: 'Tomorrow', date: TUESDAY });
    expect((await ada.json('POST', '/test/clock', { now: '2027-01-04T09:00' })).status).toBe(200);
    expect((await ada.json('POST', `/bookings/${early.id}/check-in`)).status).toBe(200);
    expect((await ada.json('POST', '/test/clock', { now: '2027-01-04T12:00' })).status).toBe(200);
    await signIn('ada', '#/bookings');
    await expect(titles(page)).toHaveText(['This afternoon', 'Tomorrow']);
    await page.getByTestId('bookings-past').click();
    await expect(titles(page)).toHaveText(['Ended at ten']);
    await page.getByTestId('bookings-all').click();
    await expect(titles(page)).toHaveText(['Ended at ten', 'This afternoon', 'Tomorrow']);
  });

  test('CAL-04, NFR-12: a meeting is over when its end has passed in its own building', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'In Berlin', start: '09:00', end: '10:00' });
    await ada.book({ title: 'In London', roomId: 'R-MILL', start: '09:00', end: '10:00' });           // ends at 11:00 Berlin time
    await signIn('ada', '#/bookings');
    for (const [now, upcoming, past] of [['09:59', ['In Berlin', 'In London'], []], ['10:00', ['In London'], ['In Berlin']], ['11:00', [], ['In Berlin', 'In London']]] as const) {
      expect((await ada.json('POST', '/test/clock', { now: `2027-01-04T${now}` })).status).toBe(200);
      await page.getByTestId('bookings-all').click();
      await expect(titles(page)).toHaveCount(2);
      await page.getByTestId('bookings-upcoming').click();
      await expect(titles(page)).toHaveText([...upcoming]);
      await page.getByTestId('bookings-past').click();
      await expect(titles(page)).toHaveText([...past]);
    }
  });

  test('CAL-04: the next meeting is found behind a whole page of meetings that are over', async ({ page, signIn, as }) => {
    const fran = await as('fran');                                                             // BR-15: admins have no quota
    for (let n = 0; n < 26; n += 1) {                                                          // the page loads 25 at a time
      const at = (m: number) => `${String(9 + Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
      await fran.book({ title: `Over ${n}`, start: at(n * 15), end: at(n * 15 + 15) });
    }
    await fran.book({ title: 'Next one', date: TUESDAY });
    expect((await fran.json('POST', '/test/clock', { now: '2027-01-04T18:00' })).status).toBe(200);
    await signIn('fran', '#/bookings');
    await expect(titles(page)).toHaveText(['Next one']);
    await expect(page.getByTestId('bookings-more')).toBeHidden();
  });

  test('CAL-04: a slow answer for one view never ends up in the next one', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'Yesterday' });
    await ada.book({ title: 'Later', date: '2027-01-06' });
    expect((await ada.json('POST', '/test/clock', { now: '2027-01-05T08:00' })).status).toBe(200);
    let answerNow = () => {};
    const held = new Promise<void>((resolve) => { answerNow = resolve; });
    await page.route(/\/api\/v1\/bookings\?.*status=pending/, async (route) => { await held; await route.continue(); });
    await signIn('ada', '#/bookings');                                                         // Upcoming: its answer is held back
    await page.getByTestId('bookings-past').click();
    await expect(titles(page)).toHaveText(['Yesterday']);
    const late = page.waitForResponse(/status=pending/);
    answerNow();
    await late;
    await settled(page);
    await expect(titles(page)).toHaveText(['Yesterday']);
  });

  test('BR-13, CAL-06: moving a booking confirms the new time, and its history shows the old and the new one', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const booked = await ada.book({ title: 'Moves', date: TUESDAY, start: '10:00', end: '11:00' });
    await signIn('ada', '#/bookings');
    await page.getByTestId('edit-booking').click();
    await page.getByTestId('edit-start').selectOption('14:00');
    await page.getByTestId('edit-end').selectOption('15:00');
    await page.getByTestId('edit-dialog-submit').click();
    await expect(page.getByTestId('toast')).toHaveText('Updated Cedar: Tue 5 Jan 14:00–15:00');
    expect(await ada.get(booked.id)).toMatchObject({ date: TUESDAY, start: '14:00', end: '15:00', title: 'Moves' });
    await page.getByTestId('booking-history').click();
    const change = page.getByTestId('history-entry').filter({ hasText: 'Booking changed' });
    await expect(change).toContainText('start: "10:00" → "14:00"');
    await expect(change).toContainText('end: "11:00" → "15:00"');
    await expect(change).not.toContainText('title:');
  });

  test('BR-10, API-01: a refused change says why in the dialog and keeps the booking as it was', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await (await as('bo')).book({ date: TUESDAY, start: '14:00', end: '15:00' });
    const mine = await ada.book({ title: 'Stays', date: TUESDAY, start: '10:00', end: '11:00' });
    await signIn('ada', '#/bookings');
    await page.getByTestId('edit-booking').click();
    await page.getByTestId('edit-start').selectOption('14:00');
    await page.getByTestId('edit-end').selectOption('15:00');
    await page.getByTestId('edit-dialog-submit').click();
    await expect(page.getByTestId('edit-dialog-error')).toHaveText('Cedar is already booked 14:00-15:00');
    expect(await ada.get(mine.id)).toMatchObject({ start: '10:00', end: '11:00', version: mine.version });
  });
});

test.describe('Notifications', () => {
  test('NOTIF-03: marking one as read lowers the unread count by one and stays read after a reload', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'First', start: '09:00', end: '10:00' });
    await ada.book({ title: 'Second', start: '10:00', end: '11:00' });
    await signIn('ada', '#/notifications');
    await expect(page.getByTestId('unread-count')).toHaveText('2');
    await page.getByTestId('notification').filter({ hasText: 'Booked: First' }).getByTestId('mark-read').click();
    await expect(page.getByTestId('unread-count')).toHaveText('1');
    await page.reload();
    await expect(page.getByTestId('notification')).toHaveCount(2);
    await expect(page.getByTestId('mark-read')).toHaveCount(1);
    await expect(page.getByTestId('notification').filter({ hasText: 'Booked: Second' }).getByTestId('mark-read')).toBeVisible();
    expect((await ada.json('GET', '/me/notifications?unread=true')).body.unread).toBe(1);
  });

  test('NOTIF-06: the link opens the booking the notification is about', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'Another one', start: '09:00', end: '10:00' });
    const about = await ada.book({ title: 'The one', start: '10:00', end: '11:00' });
    await signIn('ada', '#/notifications');
    await page.getByTestId('notification').filter({ hasText: 'Booked: The one' }).getByTestId('notification-link').click();
    await expect(titles(page)).toHaveText(['The one']);
    await expect(page.getByTestId('booking-row')).toHaveAttribute('data-booking-id', about.id);
  });

  test('BR-22, NOTIF-06: a waitlist offer links to the waitlist, where the room can be claimed', async ({ page, signIn, as }) => {
    const [ada, bo] = [await as('ada'), await as('bo')];
    const taken = await ada.book({ date: TUESDAY });
    expect((await bo.json('POST', '/waitlist', { roomId: 'R-CEDAR', date: TUESDAY, start: '09:00', end: '10:00' })).status).toBe(201);
    await ada.cancel(taken.id);
    await signIn('bo', '#/notifications');
    const offer = page.getByTestId('notification').filter({ hasText: 'Cedar is free' });
    await expect(offer).toContainText('before 08:30');
    await offer.getByTestId('notification-link').click();
    await page.getByTestId('claim').click();
    await page.getByTestId('claim-title').fill('Got it');
    await page.getByTestId('claim-dialog-submit').click();
    await expect(page.getByTestId('waitlist-entry')).toContainText('Claimed');
    expect((await bo.list({ mine: 'true' })).map((b) => [b.title, b.start])).toEqual([['Got it', '09:00']]);
  });
});

test('CAL-05: a new feed address replaces the old one, which stops working', async ({ page, signIn }) => {
  await signIn('ada', '#/settings');
  const shown = page.getByTestId('feed-url');
  await expect(shown).toContainText('/calendar/feed_');
  const old = (await shown.textContent())!;
  expect((await page.request.get(old)).status()).toBe(200);
  await page.getByTestId('regen-feed').click();
  await expect(page.getByTestId('toast')).toContainText('the old one stops working');
  await expect(shown).not.toHaveText(old);
  expect((await page.request.get((await shown.textContent())!)).status()).toBe(200);
  expect((await page.request.get(old)).status()).toBe(404);
});

test('WS-01 (AC-06): a reservation can be looked up by its ID and cancelled, which frees the seat', async ({ page, signIn }) => {
  const made = await page.request.post('/reservations', { data: { sessionId: 'CT-101', attendeeAlias: 'Tester One', requestKey: 'seat-1' } });
  expect(made.status()).toBe(201);
  const { id } = await made.json();
  await signIn('bo', '#/workshops');
  const session = page.locator('[data-testid="session-row"][data-session-id="CT-101"]');
  await expect(session.getByTestId('session-remaining')).toHaveText('1');                      // capacity 2
  await page.getByTestId('lookup-id').fill(id);
  await page.getByTestId('lookup-submit').click();
  await expect(page.getByTestId('reservation-id')).toHaveText(id);
  await expect(page.getByTestId('reservation-detail')).toContainText('Tester One · CT-101 · seat-1');
  await expect(page.getByTestId('reservation-status')).toHaveText('Active');
  await page.getByTestId('cancel-reservation').click();
  await expect(page.getByTestId('reservation-status')).toHaveText('Cancelled');
  await expect(session.getByTestId('session-remaining')).toHaveText('2');
  await expect(page.getByTestId('cancel-reservation')).toHaveCount(0);
  await page.getByTestId('lookup-id').fill('RS-missing');
  await page.getByTestId('lookup-submit').click();
  await expect(page.getByTestId('lookup-error')).toHaveText(/not found/i);
  await expect(page.getByTestId('reservation-detail')).toHaveCount(0);
});

test('VIEW-15: every digit can be typed into a date field', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  for (const [typed, shown] of [['19092027', '19/09/2027'], ['23/04/2027', '23/04/2027'], ['05062028', '05/06/2028'], ['17012027', '17/01/2027']]) {
    await page.getByTestId('search-date').fill('');
    await page.getByTestId('search-date').pressSequentially(typed);
    await expect(page.getByTestId('search-date')).toHaveValue(shown);
  }
});

test('SRCH-02: moving the start past the end keeps a valid time window, and the search uses it', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await expect(page.getByTestId('search-end')).toHaveValue('10:00');
  await page.getByTestId('search-start').selectOption('11:00');
  await expect(page.getByTestId('search-end')).toHaveValue(/^1[1-9]:(00|15|30|45)$/);
  const end = await page.getByTestId('search-end').inputValue();
  expect(end > '11:00').toBe(true);
  const asked = page.waitForResponse((r) => r.url().includes('/api/v1/rooms?'));
  await page.getByTestId('search-submit').click();
  const answer = await asked;
  expect(answer.status()).toBe(200);
  expect([new URL(answer.url()).searchParams.get('start'), new URL(answer.url()).searchParams.get('end')]).toEqual(['11:00', end]);
  await expect(page.getByTestId('book-room').first()).toBeVisible();
});

test('SUP-03: a sent message is confirmed, appears in the conversation, and the box is empty for the next one', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const asked = (await ada.json('POST', '/support/requests', { topic: 'ROOM', subject: 'Wifi', message: 'It is down.', requestKey: 'k' })).body;
  await signIn('ada', `#/help?id=${asked.id}`);
  await page.getByTestId('support-reply').fill('Still down.');
  await page.getByTestId('support-send').click();
  await expect(page.getByTestId('toast')).toHaveText('Message sent');
  await expect(page.getByTestId('support-message')).toHaveCount(2);
  await expect(page.getByTestId('support-message').last()).toContainText('Still down.');
  await expect(page.getByTestId('support-reply')).toHaveValue('');
  const stored = (await ada.json('GET', `/support/requests/${asked.id}`)).body;
  expect(stored.messages.map((m: { body: string }) => m.body)).toEqual(['It is down.', 'Still down.']);
});

test('VIEW-18: on Settings a button appears only when it stays where it is and works', async ({ page, signIn }) => {
  let answerNow = () => {};
  const held = new Promise<void>((resolve) => { answerNow = resolve; });
  await page.route('**/api/v1/me/notification-preferences', async (route) => { await held; await route.continue(); });   // the list above the buttons is slow
  const asked = page.waitForRequest('**/api/v1/me/notification-preferences');
  await signIn('ada', '#/settings');
  await asked;
  const button = page.getByTestId('new-token');
  await expect(page.getByRole('heading', { name: 'Settings', level: 2 })).toBeVisible();
  await expect(button).toBeHidden();
  answerNow();
  await button.click();
  await page.getByTestId('token-name').fill('first try');
  await page.getByTestId('token-dialog-submit').click();
  await expect(page.getByTestId('token').filter({ hasText: 'first try' })).toBeVisible();
});

test('VIEW-18: when Settings cannot load, it says so and the password can still be changed', async ({ page, signIn }) => {
  await page.route('**/api/v1/me/calendar-feed', (route) => route.fulfill({ status: 503, json: { error: { code: 'STORAGE_UNAVAILABLE', message: 'The database is unavailable; nothing was changed', requestId: 'r1' } } }));
  await signIn('ada', '#/settings');
  await expect(page.locator('#settings-error')).toContainText('The database is unavailable');
  await page.getByTestId('change-password').click();
  await expect(page.getByTestId('password-dialog')).toBeVisible();
});

test('VIEW-18: a slow first visit to Settings does not make a button act twice after coming back', async ({ page, signIn }) => {
  let answerNow = () => {};
  const held = new Promise<void>((resolve) => { answerNow = resolve; });
  let visits = 0;
  await page.route('**/api/v1/me/notification-preferences', async (route) => { if (++visits === 1) await held; await route.continue(); });
  const asked = page.waitForRequest('**/api/v1/me/notification-preferences');
  await signIn('ada', '#/settings');
  await asked;
  await page.getByTestId('nav-help').click();
  await expect(page.getByRole('heading', { name: 'Help and support', level: 2 })).toBeVisible();
  await page.getByTestId('nav-settings').click();
  await expect(page.getByTestId('regen-feed')).toBeVisible();
  answerNow();                                                                                     // the first visit gets its answer only now
  await settled(page);
  let newLinks = 0;
  page.on('request', (request) => { if (request.method() === 'POST' && request.url().endsWith('/me/calendar-feed')) newLinks += 1; });
  await page.getByTestId('regen-feed').click();
  await expect(page.getByTestId('toast')).toBeVisible();
  await settled(page);
  expect(newLinks).toBe(1);
});
