import type { Page } from '@playwright/test';
import { expect, settled, test, TODAY } from '../support/fixtures.ts';

// Page rules that a fifth random sample of small bugs (seed 5, 2026-12-30) showed nobody checked. The name says which rule.
const TUESDAY = '2027-01-05';
const row = (page: Page, id: string) => page.locator(`[data-testid="booking-row"][data-booking-id="${id}"]`);

for (const [day, now, opensOn] of [['a Monday', '2027-01-04T08:00', '04/01/2027'], ['a Saturday', '2027-01-09T10:00', '11/01/2027'],
  ['a Sunday', '2027-01-10T10:00', '11/01/2027']]) {
  test(`VIEW-08: opened on ${day}, the floor view shows ${opensOn}`, async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/test/clock', { now })).status).toBe(200);
    await signIn('ada', '#/floors');
    await expect(page.getByTestId('floors-date')).toHaveValue(opensOn);
  });
}

test('SRCH-04: when nothing is free, each suggestion says what differs: the time, or the missing equipment', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  for (const roomId of ['R-CEDAR', 'R-EMBER']) await fran.book({ roomId, date: TUESDAY, start: '09:00', end: '11:00' });
  await signIn('ada', '#/find');
  await page.getByTestId('search-building').selectOption('B-HQ');
  await page.getByTestId('search-date').fill('05/01/2027');
  await page.getByTestId('search-start').selectOption('10:00');
  await page.getByTestId('search-end').selectOption('11:00');
  await page.getByTestId('search-people').fill('8');
  await page.getByTestId('search-equipment-whiteboard').check();
  await page.getByTestId('search-equipment-video').check();                  // Boreal is free and has no video conferencing
  await page.getByTestId('search-submit').click();
  await expect(page.getByTestId('suggestion')).toHaveText(['Cedar at 11:00–12:00', 'Ember at 11:15–12:15', 'Boreal at the same time (no Video conferencing)']);
});

test('CHK-03: only a meeting that was ended early says so, with the end it was booked until', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const short = await ada.book({ title: 'Ended', start: '09:00', end: '12:00' });
  const whole = await ada.book({ title: 'Whole', roomId: 'R-BOREAL', date: TUESDAY, start: '09:00', end: '12:00' });
  expect((await (await as('fran')).json('POST', '/test/clock', { now: `${TODAY}T10:05` })).status).toBe(200);
  expect((await ada.json('POST', `/bookings/${short.id}/end`)).status).toBe(200);
  await signIn('fran', '#/all');
  await expect(row(page, short.id)).toContainText('ended early (booked until 12:00)');
  await expect(row(page, whole.id)).toBeVisible();
  await expect(row(page, whole.id)).not.toContainText('ended early');
});

test('BR-18: after rejecting, the page says that the booking was rejected', async ({ page, signIn, as }) => {
  const asked = await (await as('ada')).book({ roomId: 'R-EMBER', title: 'All hands', attendeeCount: 14, date: '2027-01-07' });
  await signIn('fran', '#/approvals');
  await page.getByTestId('reject').click();
  await page.getByTestId('reject-reason').fill('Reserved for training');
  await page.getByTestId('reject-dialog-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Booking rejected');
  expect((await (await as('ada')).get(asked.id)).status).toBe('rejected');
});

test('BR-25: after changing a waitlist entry, the page says that it was saved, and the message goes away by itself', async ({ page, signIn, as }) => {
  await (await as('cy')).book({ date: TUESDAY, start: '10:00', end: '12:00' });
  const joined = await (await as('bo')).json('POST', '/waitlist', { roomId: 'R-CEDAR', date: TUESDAY, start: '10:00', end: '11:00' });
  expect(joined.status).toBe(201);
  await page.clock.install();
  await signIn('fran', '#/admin?section=waitlist');
  await page.getByTestId('edit-wait').click();
  await page.getByTestId('wait-end').selectOption('11:30');
  await page.getByTestId('wait-dialog-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved');
  await expect(page.getByTestId('wait-row')).toContainText('10:00–11:30');
  await page.clock.runFor(6_000);
  await expect(page.getByTestId('toast')).toBeHidden();
});

test('AUD-03: a long audit log comes in parts of 50; "More" adds the rest and then goes away', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  for (let n = 1; n <= 52; n += 1) expect((await fran.json('PATCH', '/users/U-BO', { displayName: `Bo ${n}` })).status).toBe(200);
  await signIn('fran', '#/audit?action=USER_UPDATED');
  await expect(page.getByTestId('audit-row')).toHaveCount(50);
  await page.getByTestId('audit-more').click();
  await expect(page.getByTestId('audit-row')).toHaveCount(52);
  await expect(page.getByTestId('audit-more')).toBeHidden();
});

test('AGENT-01: showing removed bookings through the tool keeps the other filters in use', async ({ page, signIn, agent, as }) => {
  const [ada, bo] = [await as('ada'), await as('bo')];
  await ada.cancel((await ada.book({ title: 'Gone, Ada' })).id);
  await bo.cancel((await bo.book({ roomId: 'R-DUNE', title: 'Gone, Bo' })).id);
  await ada.book({ roomId: 'R-BOREAL', title: 'Live, Ada' });
  await signIn('fran', '#/all?organizer=U-ADA');
  const rows = page.getByTestId('all-booking-list').getByTestId('booking-row');
  await expect(rows).toHaveCount(1);
  await expect.poll(() => agent.names()).toContain('show_removed_bookings');
  await agent.call('show_removed_bookings', { shown: true });
  await expect(rows).toHaveCount(2);
  await settled(page);
  await expect(page.getByTestId('all-organizer')).toHaveValue('U-ADA');
  await expect(rows.filter({ hasText: 'Gone, Bo' })).toHaveCount(0);
});

test('AUTH-06: only assistants are offered as the people who may book for somebody', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=users');
  const edit = page.getByTestId('user-row').filter({ hasText: 'Ada Lindqvist' }).first().getByTestId('edit-user');
  await edit.click();
  await expect(page.locator('[data-testid^="user-delegates-U-"]')).toHaveCount(1);
  await expect(page.getByTestId('user-delegates-U-CY')).toBeChecked();
  await page.getByTestId('user-dialog-close').click();
  expect((await (await as('fran')).json('PATCH', '/users/U-BO', { role: 'assistant' })).status).toBe(200);
  await page.reload();
  await edit.click();
  await expect(page.locator('[data-testid^="user-delegates-U-"]')).toHaveCount(2);
});

for (const [view, hash, organizer] of [['day', `#/schedule?building=B-HQ&date=${TUESDAY}`, 'schedule-organizer'], ['week', `#/week?room=R-CEDAR&date=${TUESDAY}`, 'week-organizer']] as const) {
  test(`CAL-01, CAL-03: the ${view} view says whose meeting it is, and who booked it only if that was somebody else`, async ({ page, signIn, as }) => {
    await (await as('cy')).book({ title: 'For Ada', date: TUESDAY, start: '09:00', end: '10:00', organizerId: 'U-ADA' });
    await (await as('bo')).book({ title: 'Own', date: TUESDAY, start: '11:00', end: '12:00' });
    await signIn('bo', hash);
    await expect(page.getByTestId(organizer)).toHaveText(['Ada Lindqvist', 'Bo Marsh']);
    await expect(page.getByText('Booked by Cy Okafor')).toHaveCount(1);
    await expect(page.getByText('Booked by Bo Marsh')).toHaveCount(0);
    await expect(page.getByTitle('Booked by Bo Marsh')).toHaveCount(0);               // nor in the day view's tooltip
  });
}
