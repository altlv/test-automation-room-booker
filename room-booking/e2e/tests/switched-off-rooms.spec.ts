import { expect, test, type ApiUser } from '../support/fixtures.ts';

// The owner's two rules of 31 December 2026 as people meet them: ROOM-11 (another room when one is switched off) and
// BR-18 (only admins approve their own requests). After every action the test asks the server.
const book = async (user: ApiUser, key: string, more = {}) => {
  const made = await user.json('POST', '/bookings', { roomId: 'R-CEDAR', title: 'Planning', attendeeCount: 2, date: '2027-01-05', start: '10:00', end: '11:00', requestKey: key, ...more });
  expect(made.status).toBe(201);
  return made.body;
};
const switchOff = async (fran: ApiUser) => expect((await fran.json('PATCH', '/rooms/R-CEDAR', { bookable: false })).status).toBe(200);

test('ROOM-11: from the notification to another room, in one choice', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const held = await book(ada, 'held');
  await switchOff(fran);
  await signIn('ada', '#/notifications');
  await page.getByTestId('notification').filter({ hasText: 'Choose another room: Planning' }).getByRole('link').first().click();
  await expect(page.getByTestId('needs-new-room')).toHaveText('Needs a new room');
  await page.getByTestId('move-booking').click();
  await expect(page.getByTestId('move-room').locator('option')).toHaveText(['Ember (20 seats)', 'Dune (2 seats)', 'Atlas (4 seats)']);
  await page.getByTestId('move-room').selectOption({ label: 'Atlas (4 seats)' });
  await page.getByTestId('move-dialog-submit').click();
  await expect(page.getByTestId('booking-row')).toContainText('Atlas');
  await expect(page.getByTestId('needs-new-room')).toHaveCount(0);
  expect((await ada.json('GET', `/bookings/${held.id}`)).body).toMatchObject({ roomId: 'R-ATLAS', start: '10:00', end: '11:00', status: 'active' });
});

test('ROOM-11: with no other room free, the dialog says so and leads to Find a room', async ({ page, signIn, as }) => {
  const [ada, bo, fran] = [await as('ada'), await as('bo'), await as('fran')];
  const held = await book(ada, 'held', { attendeeCount: 11 });
  await book(bo, 'ember', { roomId: 'R-EMBER' });
  await switchOff(fran);
  await signIn('ada', '#/bookings');
  await page.getByTestId('move-booking').click();
  await expect(page.getByTestId('move-dialog-intro')).toContainText('no other room in the building is free');
  await page.getByTestId('move-dialog-submit').click();
  await expect(page).toHaveURL(/#\/find/);
  expect((await ada.json('GET', `/bookings/${held.id}`)).body).toMatchObject({ roomId: 'R-CEDAR', status: 'active' });
});

test('ROOM-11: only bookings in the room that was switched off ask for another one', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  await book(ada, 'off');
  await book(ada, 'stays', { roomId: 'R-ATLAS', start: '14:00', end: '15:00' });
  await switchOff(await as('fran'));
  await signIn('ada', '#/bookings');
  await expect(page.getByTestId('booking-row')).toHaveCount(2);
  await expect(page.getByTestId('move-booking')).toHaveCount(1);
  await expect(page.getByTestId('booking-row').filter({ hasText: 'Atlas' }).getByTestId('needs-new-room')).toHaveCount(0);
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
