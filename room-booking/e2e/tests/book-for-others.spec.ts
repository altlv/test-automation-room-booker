import type { Page } from '@playwright/test';
import { expect, test, type ApiUser, type Username } from '../support/fixtures.ts';

// BR-14 and BR-24 on the pages: whoever is chosen as the organizer gets the booking, and it says who made it.
// The server's side of the same rules is in pytest (tests/test_book_for_others.py).
type Stored = { title: string; organizerId: string; createdBy: string; roomId: string; date: string };

async function openDialog(page: Page, room = 'R-CEDAR') {
  await page.getByRole('button', { name: 'Search' }).click();
  await page.locator(`[data-testid="room-row"][data-room-id="${room}"]`).getByTestId('book-room').click();
}
async function stored(fran: ApiUser, title: string) {
  return (await fran.list({ from: '2027-01-04', includePast: 'true' }) as unknown as Stored[]).filter((b) => b.title === title);
}

test('BR-14: an admin is not offered the auditor, who cannot have bookings, as organizer', async ({ page, signIn }) => {
  await signIn('fran', '#/find');
  await openDialog(page);
  await expect(page.getByTestId('book-organizer').getByRole('option')).toHaveText(['Fran Duval (me)', 'Ada Lindqvist', 'Bo Marsh', 'Cy Okafor']);
});

const CASES: { who: Username; id: string; choice: string; organizer: string }[] = [
  { who: 'cy', id: 'U-CY', choice: 'Ada Lindqvist', organizer: 'U-ADA' },
  { who: 'cy', id: 'U-CY', choice: 'Cy Okafor (me)', organizer: 'U-CY' },
  { who: 'fran', id: 'U-FRAN', choice: 'Bo Marsh', organizer: 'U-BO' },
];
for (const { who, id, choice, organizer } of CASES) {
  test(`BR-14: ${who} books with "${choice}" as organizer, and the booking belongs to ${organizer}`, async ({ page, signIn, as }) => {
    await signIn(who, '#/find');
    await openDialog(page);
    await page.getByTestId('book-meeting-title').fill('Board prep');
    await page.getByTestId('book-organizer').selectOption({ label: choice });
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
    const found = await stored(await as('fran'), 'Board prep');
    expect(found.map((b) => [b.organizerId, b.createdBy])).toEqual([[organizer, id]]);
  });
}

test('BR-14, REC-04: a repeating booking for Ada is hers on every date, and says Cy made it', async ({ page, signIn, as }) => {
  await signIn('cy', '#/find');
  await openDialog(page);
  await page.getByTestId('book-meeting-title').fill('Weekly prep');
  await page.getByTestId('book-organizer').selectOption({ label: 'Ada Lindqvist' });
  await page.getByTestId('book-repeat').selectOption('weekly');
  await page.getByTestId('book-count').fill('3');
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByTestId('toast')).toBeVisible();
  const found = await stored(await as('fran'), 'Weekly prep');
  expect(found.map((b) => [b.date, b.organizerId, b.createdBy]).sort()).toEqual(
    ['2027-01-04', '2027-01-11', '2027-01-18'].map((date) => [date, 'U-ADA', 'U-CY']));
});

test('BR-14: an assistant can choose only themself and the people who chose them; an employee has no choice', async ({ page, signIn }) => {
  await signIn('cy', '#/find');
  await openDialog(page);
  await expect(page.getByTestId('book-organizer').getByRole('option')).toHaveText(['Cy Okafor (me)', 'Ada Lindqvist']);
  await signIn('bo', '#/find');
  await page.reload();
  await openDialog(page);
  await expect(page.getByTestId('book-meeting-title')).toBeVisible();
  await expect(page.getByTestId('book-organizer')).toHaveCount(0);
});

test('VIEW-02: an assistant changes and cancels a booking Ada made herself, and both reach the server', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const hers = await ada.book({ title: 'Ada alone', start: '15:00', end: '16:00' });
  await signIn('cy', '#/bookings');
  const row = page.locator(`[data-booking-id="${hers.id}"]`);
  await row.getByTestId('edit-booking').click();
  await page.getByTestId('edit-meeting-title').fill('Ada and guest');
  await page.getByTestId('edit-dialog-submit').click();
  await expect(row).toContainText('Ada and guest');
  expect(await ada.get(hers.id)).toMatchObject({ title: 'Ada and guest', organizerId: 'U-ADA', createdBy: 'U-ADA' });
  await row.getByTestId('cancel-booking').click();
  await page.getByTestId('cancel-dialog-submit').click();
  await expect.poll(async () => (await ada.get(hers.id)).status).toBe('cancelled');
});

test('BR-16: the invite list offers everyone but the organizer, whoever that is', async ({ page, signIn, as }) => {
  await signIn('cy', '#/find');
  await openDialog(page);
  const invite = (name: string) => page.getByRole('group', { name: 'Invite colleagues' }).getByRole('checkbox', { name });
  await expect(invite('Cy Okafor')).toBeHidden();
  await invite('Ada Lindqvist').check();
  await page.getByTestId('book-organizer').selectOption({ label: 'Ada Lindqvist' });
  await expect(invite('Ada Lindqvist')).toBeHidden();
  await invite('Cy Okafor').check();
  await page.getByTestId('book-meeting-title').fill('Both of us');
  await page.getByTestId('book-attendees').fill('2');
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
  const [made] = await stored(await as('fran'), 'Both of us') as unknown as { organizerId: string; attendees: { id: string }[] }[];
  expect([made.organizerId, made.attendees.map((a) => a.id)]).toEqual(['U-ADA', ['U-CY']]);
});

test('BR-26, BR-22: Cy waits for Ada, sees her offer on his waitlist and claims the room for her', async ({ page, signIn, as }) => {
  const bo = await as('bo'), fran = await as('fran');
  const taken = await bo.book({ start: '15:00', end: '16:00' });
  await signIn('cy', '#/find');
  await page.getByTestId('search-start').selectOption('15:00');
  await page.getByTestId('search-end').selectOption('16:00');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('join-waitlist').click();
  await expect(page.getByTestId('wait-for').getByRole('option')).toHaveText(['Cy Okafor (me)', 'Ada Lindqvist']);
  await page.getByTestId('wait-for').selectOption({ label: 'Ada Lindqvist' });
  await page.getByTestId('wait-dialog-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Ada Lindqvist is number 1 on the waitlist for Cedar');
  await bo.cancel(taken.id);
  await page.getByTestId('nav-waitlist').click();
  await expect(page.getByTestId('waitlist-contact')).toHaveText('Contact person: Ada Lindqvist');
  await page.getByTestId('claim').click();
  await page.getByRole('dialog').getByRole('textbox').first().fill('Hers after all');
  await page.getByTestId('claim-dialog-submit').click();
  await expect.poll(async () => (await stored(fran, 'Hers after all')).map((b) => [b.organizerId, b.createdBy])).toEqual([['U-ADA', 'U-CY']]);
});

for (const [view, who, hash, holder] of [
  ['All bookings', 'fran', '#/all', '[data-testid="all-list"], main'],
  ['Approvals', 'fran', '#/approvals', '[data-testid="approval-row"]'],
  ['the week view', 'bo', '#/week?room=R-EMBER&date=2027-01-07', 'main'],
] as const) {
  test(`BR-24: ${view} says that Cy made Ada's booking`, async ({ page, signIn, as }) => {
    await (await as('cy')).book({ roomId: 'R-EMBER', title: 'All hands', attendeeCount: 14, date: '2027-01-07', organizerId: 'U-ADA' });
    await signIn(who, hash);
    await expect(page.locator(holder).first()).toContainText('Booked by Cy Okafor');
  });
}
