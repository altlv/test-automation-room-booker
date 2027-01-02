import type { Page } from '@playwright/test';
import { expect, test, type ApiUser } from '../support/fixtures.ts';

// What the third review found on the pages (VETTING.md, EXPLORATORY.md E-67 to E-76): an approver decided on something else
// than the page showed, an open form undid somebody's change, and messages said "Booked" for a request.
const TUESDAY = '2027-01-05';
const WEDNESDAY = '2027-01-06';
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const adminRow = (page: Page, id: string) => page.locator(`[data-testid="admin-room-row"][data-room-id="${id}"]`);
const foundRow = (page: Page, id: string) => page.locator(`[data-testid="room-row"][data-room-id="${id}"]`);
const change = async (user: ApiUser, url: string, body: unknown, method: 'PATCH' | 'POST' = 'PATCH') => {
  const { status, body: answer } = await user.json(method, url, body);
  expect(status, JSON.stringify(answer)).toBeLessThan(300);
  return answer;
};

for (const [button, status] of [['approve', 'active'], ['reject', 'rejected']] as const) {
  test(`BR-18, BR-19: ${button} on a request that changed since the page opened decides nothing and shows the new request`, async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const asked = await ada.book({ roomId: 'R-AURORA', date: WEDNESDAY, start: '10:00', end: '11:00', title: 'Short chat' });
    await signIn('fran', '#/approvals');
    const row = page.locator(`[data-testid="approval-row"][data-booking-id="${asked.id}"]`);
    await expect(row).toContainText('10:00–11:00');
    await change(ada, `/bookings/${asked.id}`, { start: '08:00', end: '20:00', attendeeCount: 16 });
    const decide = async () => {
      await row.getByTestId(button).click();
      if (button === 'approve') return;
      await page.getByTestId('reject-reason').fill('Needed for the audit');
      await save(page, 'reject-dialog');
    };
    await decide();
    await expect(page.getByText('The booking was changed by someone else')).toBeVisible();
    expect((await ada.get(asked.id)).status).toBe('pending');
    await expect(row).toContainText('08:00–20:00');
    await decide();
    await expect(row).toHaveCount(0);
    expect((await ada.get(asked.id)).status).toBe(status);
  });
}

test('ROOM-07, ROOM-11: saving a note in a form opened earlier does not undo what another admin changed', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('fran', '#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await change(fran, '/rooms/R-CEDAR', { bookable: false, policies: { requiresApproval: true } });
  await page.getByTestId('room-notes-field').fill('New chairs');
  await save(page, 'room-dialog');
  await expect.poll(async () => (await fran.json('GET', '/rooms/R-CEDAR')).body).toMatchObject(
    { notes: 'New chairs', bookable: false, policies: { requiresApproval: true } });
});

test('BR-18: changing an approved booking says that it waits for approval again, on the page and in the message', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const held = await ada.book({ roomId: 'R-AURORA', date: WEDNESDAY, start: '10:00', end: '11:00', title: 'Board prep' });
  await change(fran, `/bookings/${held.id}/approve`, undefined, 'POST');
  await signIn('ada', '#/bookings');
  const row = page.locator(`[data-booking-id="${held.id}"]`).first();
  await row.getByTestId('edit-booking').click();
  await page.getByTestId('edit-end').selectOption('10:45');
  await save(page, 'edit-dialog');
  await expect(page.getByTestId('toast')).toHaveText('Updated Aurora boardroom: Wed 6 Jan 10:00–10:45; it now waits for approval');
  expect((await ada.get(held.id)).status).toBe('pending');
  const told = (await ada.json('GET', '/me/notifications')).body.notifications.find((n: { type: string }) => n.type === 'BOOKING_CHANGED');
  expect(told.body).toContain('It needs approval.');
});

test('BR-18, BR-22: claiming an approval room says "requested", not "booked"', async ({ page, signIn, as }) => {
  const [bo, ada] = [await as('bo'), await as('ada')];
  const held = await bo.book({ roomId: 'R-AURORA', date: WEDNESDAY, start: '10:00', end: '11:00' });
  await change(ada, '/waitlist', { roomId: 'R-AURORA', date: WEDNESDAY, start: '10:00', end: '11:00' }, 'POST');
  await bo.cancel(held.id);
  await signIn('ada', '#/waitlist');
  await page.getByTestId('claim').click();
  await page.getByTestId('claim-title').fill('Board prep');
  await save(page, 'claim-dialog');
  await expect(page.getByTestId('toast')).toHaveText('Requested Aurora boardroom 10:00–11:00; waiting for approval');
  expect((await ada.list({ mine: 'true', from: WEDNESDAY })).map((b) => b.status)).toEqual(['pending']);
});

async function bookSeries(page: Page, building: string, roomId: string) {
  await page.getByTestId('search-building').selectOption(building);
  await page.getByTestId('search-date').fill('05/01/2027');
  await page.getByTestId('search-start').selectOption('10:00');
  await page.getByTestId('search-end').selectOption('11:00');
  await page.getByTestId('search-submit').click();
  await foundRow(page, roomId).getByTestId('book-room').click();
  await page.getByTestId('book-meeting-title').fill('Weekly');
  await page.getByTestId('book-repeat').selectOption('weekly');
  await page.getByTestId('book-count').fill('2');
}

test('BR-18, REC-01: a series in an approval room says that it was requested', async ({ page, signIn, as }) => {
  await signIn('ada', '#/find');
  await bookSeries(page, 'B-NORTH', 'R-AURORA');
  await save(page, 'book-dialog');
  await expect(page.getByTestId('toast')).toHaveText('Requested 2 bookings; waiting for approval.');
  expect((await (await as('ada')).list({ mine: 'true', from: TUESDAY })).map((b) => b.status)).toEqual(['pending', 'pending']);
});

test('REC-02: a refused series names each date and the reason', async ({ page, signIn, as }) => {
  await signIn('ada', '#/find');
  await bookSeries(page, 'B-HQ', 'R-CEDAR');
  await change(await as('fran'), '/rooms/R-CEDAR', { bookable: false });
  await save(page, 'book-dialog');
  const said = page.getByTestId('book-dialog-error');
  await expect(said).toContainText('Tue 5 Jan (Cedar is not available for booking from 04/01/2027 08:00)');
  await expect(said).toContainText('Tue 12 Jan (Cedar is not available for booking from 04/01/2027 08:00)');
  expect(await (await as('ada')).list({ mine: 'true' })).toEqual([]);
});

test('SRCH-02, ROOM-07: a room is not offered for longer than it can be booked', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('search-building').selectOption('B-WEST');
  await page.getByTestId('search-date').fill('05/01/2027');
  await page.getByTestId('search-start').selectOption('10:00');
  await page.getByTestId('search-end').selectOption('12:15');
  await page.getByTestId('search-submit').click();
  await expect(foundRow(page, 'R-KILN').getByTestId('room-status')).toHaveText('Longer than this room allows');
  await expect(foundRow(page, 'R-KILN').getByRole('button')).toHaveCount(0);
  await expect(foundRow(page, 'R-MILL').getByTestId('book-room')).toBeVisible();
});
