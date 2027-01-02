import { expect, test, type ApiUser } from '../support/fixtures.ts';

// The owner's rules as people meet them: ROOM-11 (a room goes off limits and its bookings move; 2 January 2027) and
// BR-18 (only admins approve their own requests). After every action the test asks the server.
const book = async (user: ApiUser, key: string, more = {}) => {
  const made = await user.json('POST', '/bookings', { roomId: 'R-CEDAR', title: 'Planning', attendeeCount: 2, date: '2027-01-05', start: '10:00', end: '11:00', requestKey: key, ...more });
  expect(made.status).toBe(201);
  return made.body;
};

test('ROOM-11: an admin gives the date and time; bookings from then on move, and the organizer can pick another room', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const early = await book(ada, 'early');
  const late = await book(ada, 'late', { title: 'Review', start: '14:00', end: '15:00' });
  await signIn('fran', '#/admin?section=rooms');
  const cedar = page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]');
  await cedar.getByTestId('edit-room').click();
  await expect(page.getByTestId('room-off-date')).toBeHidden();
  await page.getByTestId('room-bookable').uncheck();
  await page.getByTestId('room-off-date').fill('05/01/2027');
  await page.getByTestId('room-off-time').fill('12:00');
  await page.getByTestId('room-dialog-submit').click();
  await expect(page.getByTestId('off-confirm')).toContainText('From 05/01/2027 12:00: confirmed bookings move to the best free room');
  expect((await ada.json('GET', `/bookings/${late.id}`)).body.roomId).toBe('R-CEDAR');              // nothing before the admin agrees
  await page.getByTestId('off-confirm-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved; 1 booking(s) moved, 0 cancelled');
  await expect(cedar.getByTestId('room-not-bookable')).toHaveText('Not available for booking from 05/01/2027 12:00');
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body).toMatchObject({ bookable: false, offLimitsFrom: '2027-01-05T12:00' });
  expect((await ada.json('GET', `/bookings/${early.id}`)).body).toMatchObject({ roomId: 'R-CEDAR', status: 'active' });

  await page.goto('about:blank');
  await signIn('ada', '#/notifications');
  await page.getByTestId('notification').filter({ hasText: 'Moved to Ember: Review' }).getByRole('link').first().click();
  const moved = page.locator(`[data-testid="booking-row"][data-booking-id="${late.id}"]`);
  await expect(moved).toContainText('Ember');
  await moved.getByTestId('move-booking').click();
  await expect(page.getByTestId('move-room').locator('option')).toHaveText(['Boreal (8 seats)', 'Atlas (4 seats)', 'Dune (2 seats)']);
  await page.getByTestId('move-room').selectOption({ label: 'Atlas (4 seats)' });
  await page.getByTestId('move-dialog-submit').click();
  await expect(moved).toContainText('Atlas');
  expect((await ada.json('GET', `/bookings/${late.id}`)).body).toMatchObject({ roomId: 'R-ATLAS', start: '14:00', end: '15:00', status: 'active' });
});

test('ROOM-11: changing a note in a room that is already off limits keeps the moment and moves nothing', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const held = await book(ada, 'held');
  expect((await fran.json('PATCH', '/rooms/R-CEDAR', { bookable: false, offLimitsFrom: '2027-01-05T12:00' })).status).toBe(200);
  await signIn('fran', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await expect(page.getByTestId('room-off-date')).toHaveValue('05/01/2027');
  await expect(page.getByTestId('room-off-time')).toHaveValue('12:00');
  await page.getByTestId('room-notes-field').fill('New chairs');
  await page.getByTestId('room-dialog-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved');
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body).toMatchObject({ notes: 'New chairs', offLimitsFrom: '2027-01-05T12:00' });
  expect((await ada.json('GET', `/bookings/${held.id}`)).body.roomId).toBe('R-CEDAR');
});

test('ROOM-11: with only a time, the room is off limits from then today', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await page.getByTestId('room-bookable').uncheck();
  await page.getByTestId('room-off-time').fill('15:00');
  await page.getByTestId('room-dialog-submit').click();
  await page.getByTestId('off-confirm-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved');
  expect((await (await as('fran')).json('GET', '/rooms/R-CEDAR')).body.offLimitsFrom).toBe('2027-01-04T15:00');
});

test('ROOM-11: leaving the date empty means now, also when another admin has set a later date meanwhile', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('fran', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await page.getByTestId('room-bookable').uncheck();
  expect((await fran.json('PATCH', '/rooms/R-CEDAR', { bookable: false, offLimitsFrom: '2027-02-10T10:00' })).status).toBe(200);
  await page.getByTestId('room-dialog-submit').click();
  await expect(page.getByTestId('off-confirm')).toContainText('From now on');
  await page.getByTestId('off-confirm-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved');
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body.offLimitsFrom).toBe('2027-01-04T08:00');
});

test('ROOM-05: taking a room out of service asks first and says how many were moved and cancelled', async ({ page, signIn, as }) => {
  const [ada, bo, fran] = [await as('ada'), await as('bo'), await as('fran')];
  const small = await book(ada, 'small');
  const large = await book(ada, 'large', { attendeeCount: 12, start: '14:00', end: '15:00' });
  await book(bo, 'ember', { roomId: 'R-EMBER', start: '14:00', end: '15:00' });
  await signIn('fran', '#/admin?section=rooms');
  const cedar = page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]');
  await cedar.getByTestId('deactivate-room').click();
  await expect(page.getByTestId('deactivate-confirm')).toContainText('move to the best free room');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('deactivate-confirm')).toBeHidden();
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body.active).toBe(true);
  await cedar.getByTestId('deactivate-room').click();
  await page.getByTestId('deactivate-confirm-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Room out of service; 1 booking(s) moved, 1 cancelled');
  expect((await ada.json('GET', `/bookings/${small.id}`)).body).toMatchObject({ roomId: 'R-EMBER', status: 'active' });
  await page.goto('about:blank');
  await signIn('ada', '#/bookings?view=all');
  await expect(page.locator(`[data-testid="booking-row"][data-booking-id="${large.id}"]`)).toContainText('Room off limits');
});

test('ROOM-11: not agreeing changes nothing', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const held = await book(ada, 'held');
  await signIn('fran', '#/admin?section=rooms');
  await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('edit-room').click();
  await page.getByTestId('room-bookable').uncheck();
  await page.getByTestId('room-dialog-submit').click();
  await expect(page.getByTestId('off-confirm')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('off-confirm')).toBeHidden();
  expect((await fran.json('GET', '/rooms/R-CEDAR')).body.bookable).toBe(true);
  expect((await ada.json('GET', `/bookings/${held.id}`)).body.roomId).toBe('R-CEDAR');
});

test('ROOM-11, CAL-01, CAL-03: the day, the week and Find a room say from when', async ({ page, signIn, as }) => {
  expect((await (await as('fran')).json('PATCH', '/rooms/R-CEDAR', { bookable: false, offLimitsFrom: '2027-01-05T12:00' })).status).toBe(200);
  const text = 'Not available for booking from 05/01/2027 12:00';
  await signIn('ada', '#/schedule?building=B-HQ&date=2027-01-05');
  await expect(page.locator('[data-testid="schedule-row"][data-room-id="R-CEDAR"]').getByTestId('schedule-off')).toHaveText(text);
  await page.goto('#/week?room=R-CEDAR&date=2027-01-05');
  const day = (date: string) => page.locator(`[data-testid="week-day"][data-date="${date}"]`);
  await expect(day('2027-01-05').getByTestId('week-off')).toHaveText(text);
  await expect(day('2027-01-04').getByTestId('week-off')).toHaveCount(0);
  await expect(day('2027-01-06').getByTestId('week-unavailable')).toHaveText('Not available for booking');
  await page.goto('#/find');
  await expect(page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('room-off')).toHaveText(text);
});

test('BR-13: every action of a booking fits on a 1280 px wide page', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  await book(ada, 'one', { title: 'Quarterly planning with the whole team' });
  await page.setViewportSize({ width: 1280, height: 800 });
  await signIn('ada', '#/bookings');
  await expect(page.getByTestId('move-booking')).toBeVisible();
  for (const id of ['move-booking', 'edit-booking', 'cancel-booking', 'booking-history', 'booking-ics', 'report-problem']) {
    await expect(page.getByTestId(id)).toBeInViewport({ ratio: 1 });
  }
});

test('BR-13: with no other room free, the dialog says so and leads to Find a room', async ({ page, signIn, as }) => {
  const [ada, bo] = [await as('ada'), await as('bo')];
  const held = await book(ada, 'held', { attendeeCount: 11 });
  await book(bo, 'ember', { roomId: 'R-EMBER' });
  await signIn('ada', '#/bookings');
  await page.getByTestId('move-booking').click();
  await expect(page.getByTestId('move-dialog-intro')).toContainText('No other room in the building that is large enough is free');
  await page.getByTestId('move-dialog-submit').click();
  await expect(page).toHaveURL(/#\/find/);
  expect((await ada.json('GET', `/bookings/${held.id}`)).body).toMatchObject({ roomId: 'R-CEDAR', status: 'active' });
});

test('BR-18: an approver sees no Approve on their own request, and an admin does', async ({ page, signIn, as }) => {
  const [bo, ada, fran] = [await as('bo'), await as('ada'), await as('fran')];
  expect((await fran.json('PATCH', '/users/U-BO', { permissions: ['approvals'] })).status).toBe(200);
  await book(bo, 'own', { roomId: 'R-AURORA' });
  await book(ada, 'hers', { roomId: 'R-AURORA', start: '14:00', end: '15:00' });
  const admins = await book(fran, 'admins', { roomId: 'R-AURORA', start: '16:00', end: '17:00' });
  await signIn('bo', '#/approvals');
  await expect(page.getByTestId('approval-row')).toHaveCount(3);
  await expect(page.getByTestId('approve')).toHaveCount(2);
  await expect(page.getByTestId('approval-row').filter({ hasText: 'Bo' }).getByTestId('own-request')).toHaveText('Your own request: somebody else has to approve it.');
  await page.goto('about:blank');
  await signIn('fran', '#/approvals');
  await page.locator(`[data-testid="approval-row"][data-booking-id="${admins.id}"]`).getByTestId('approve').click();
  await expect(page.getByTestId('approval-row')).toHaveCount(2);
  expect((await fran.json('GET', `/bookings/${admins.id}`)).body.status).toBe('active');
});

test('BR-18: an assistant who may approve sees no Approve on what they asked for in somebody\'s name', async ({ page, signIn, as }) => {
  const [cy, ada, fran] = [await as('cy'), await as('ada'), await as('fran')];
  expect((await fran.json('PATCH', '/users/U-CY', { permissions: ['approvals'] })).status).toBe(200);
  const made = await book(cy, 'made', { roomId: 'R-AURORA', organizerId: 'U-ADA' });
  const hers = await book(ada, 'hers', { roomId: 'R-AURORA', start: '14:00', end: '15:00' });
  await signIn('cy', '#/approvals');
  const row = (id: string) => page.locator(`[data-testid="approval-row"][data-booking-id="${id}"]`);
  await expect(row(hers.id).getByTestId('approve')).toBeVisible();
  await expect(row(made.id).getByTestId('own-request')).toBeVisible();
  await expect(row(made.id).getByTestId('approve')).toHaveCount(0);
});

test('BR-18: an approver who made somebody\'s booking larger sees no Approve on it', async ({ page, signIn, as }) => {
  const [cy, ada, fran] = [await as('cy'), await as('ada'), await as('fran')];
  expect((await fran.json('PATCH', '/users/U-CY', { permissions: ['approvals'] })).status).toBe(200);
  const hers = await book(ada, 'hers', { roomId: 'R-EMBER', attendeeCount: 5 });
  expect((await cy.json('PATCH', `/bookings/${hers.id}`, { attendeeCount: 14 })).body.status).toBe('pending');
  await signIn('cy', '#/approvals');
  await expect(page.getByTestId('approval-row')).toHaveCount(1);
  await expect(page.getByTestId('own-request')).toBeVisible();
  await expect(page.getByTestId('approve')).toHaveCount(0);
});

test('BR-18, NOTIF-01: rejecting asks for a reason as required, and the organizer reads it with the name', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const hers = await book(ada, 'hers', { roomId: 'R-AURORA' });
  await signIn('fran', '#/approvals');
  await page.getByTestId('reject').click();
  const reason = page.getByRole('textbox', { name: /^Reason \(required/ });
  await expect(reason).toHaveAttribute('aria-required', 'true');
  await reason.fill('Reserved for the audit');
  await page.getByTestId('reject-dialog').getByRole('button', { name: 'Reject' }).click();
  await expect(page.getByTestId('approval-row')).toHaveCount(0);
  expect((await ada.json('GET', `/bookings/${hers.id}`)).body.status).toBe('rejected');
  const messages = (await ada.json('GET', '/me/notifications')).body.notifications as { type: string; body: string }[];
  expect(messages.find((m) => m.type === 'BOOKING_REJECTED')?.body).toContain('Reason: Reserved for the audit. Rejected by Fran Duval.');
});
