// Worked solutions to the browser exercises in EXERCISES.md. SPOILERS: try the exercise first.
import type { Page } from '@playwright/test';
import { expect, test, TODAY } from '../support/fixtures.ts';

const floors = (page: Page) => page.getByTestId('floor-room');

test('solution 8 (BR-18): Cy books the boardroom, it waits, Fran approves it on her page', async ({ page, signIn, as }) => {
  await signIn('cy', '#/find');
  await page.getByTestId('search-building').selectOption('B-NORTH');
  // Helsinki is an hour ahead of the office clock, so the page's default time is already over there.
  await page.getByTestId('search-start').selectOption('11:00');
  await page.getByTestId('search-end').selectOption('12:00');
  await page.getByTestId('search-submit').click();
  await page.getByTestId('room-row').filter({ hasText: 'Aurora boardroom' }).getByTestId('book-room').click();
  await page.getByTestId('book-meeting-title').fill('Board meeting');
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByTestId('toast')).toContainText('Aurora boardroom');
  const mine = async () => (await (await as('cy')).list({ mine: 'true', from: TODAY })).map((b) => [b.title, b.status]);
  expect(await mine()).toEqual([['Board meeting', 'pending']]);

  await page.goto('about:blank');            // changing only the part after # would keep Cy's page open
  await signIn('fran', '#/approvals');
  await page.getByRole('row').filter({ hasText: 'Board meeting' }).getByRole('button', { name: 'Approve' }).click();
  await expect.poll(mine).toEqual([['Board meeting', 'active']]);
});

test('solution 9: the floor view shows the other building after the address changes', async ({ page, signIn }) => {
  await page.route('**/api/v1/rooms?*', async (route) => { await new Promise((r) => setTimeout(r, 500)); await route.continue(); });
  await signIn('ada', `#/floors?buildingId=B-HQ&date=${TODAY}&start=09:00&end=10:00`);
  await expect(floors(page)).toHaveCount(5);
  await page.goto(`/#/floors?buildingId=B-NORTH&date=${TODAY}&start=09:00&end=10:00`);
  // These keep looking until the new floors arrive; reading the list once does not.
  await expect(floors(page).filter({ hasText: 'Aurora boardroom' })).toBeVisible();
  await expect(floors(page).filter({ hasText: 'Atlas' })).toHaveCount(0);
});

test('solution 11 (BR-22): Bo waits for a room, Ada cancels, Bo claims it on the Waitlist page', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const taken = await ada.book({ roomId: 'R-CEDAR', start: '09:00', end: '10:00' });
  await signIn('bo', '#/find');
  await page.getByTestId('room-row').filter({ hasText: 'Cedar' }).getByTestId('join-waitlist').click();
  await expect(page.getByTestId('toast')).toHaveText('You are number 1 on the waitlist for Cedar');

  await page.goto('/#/waitlist');
  const entry = page.getByTestId('waitlist-entry');
  await expect(entry).toContainText('Cedar');
  await expect(entry.getByTestId('leave')).toBeVisible();
  await expect(entry.getByTestId('claim')).toHaveCount(0);                  // still Ada's room

  await ada.cancel(taken.id);
  await page.reload();
  await entry.getByTestId('claim').click();
  await page.getByTestId('claim-title').fill('Got it');
  await page.getByTestId('claim-dialog-submit').click();
  await expect(entry.getByTestId('claim')).toHaveCount(0);
  const stored = await (await as('bo')).list({ mine: 'true', from: TODAY });
  expect(stored.map((b) => [b.roomId, b.start, b.end, b.title, b.status])).toEqual([['R-CEDAR', '09:00', '10:00', 'Got it', 'active']]);
});

for (const [choice, dates, says] of [
  ['skip_conflicts', ['2027-01-04', '2027-01-11', '2027-01-25'], 'Created 3 bookings. Not booked: Mon 18 Jan (Cedar is already booked 09:00-10:00)'],
  ['all_or_nothing', [], '1 of 4 occurrences cannot be booked; nothing was created'],
] as const) {
  test(`solution 12 (REC): four weekly meetings with one date taken, ${choice}`, async ({ page, signIn, as }) => {
    await (await as('bo')).book({ roomId: 'R-CEDAR', date: '2027-01-18', start: '09:00', end: '10:00' });
    await signIn('ada', '#/find');
    await page.getByTestId('room-row').filter({ hasText: 'Cedar' }).getByTestId('book-room').click();
    await page.getByTestId('book-meeting-title').fill('Weekly sync');
    await page.getByTestId('book-start').selectOption('09:00');
    await page.getByTestId('book-end').selectOption('10:00');
    await page.getByTestId('book-repeat').selectOption('weekly');
    await page.getByTestId('book-count').fill('4');
    await page.getByTestId('book-mode').selectOption(choice);
    await page.getByTestId('book-dialog-submit').click();
    // Skipping says so in a message; refusing keeps the dialog open with the reason.
    await expect(page.getByTestId(choice === 'skip_conflicts' ? 'toast' : 'book-dialog-error')).toContainText(says);
    const stored = await (await as('ada')).list({ mine: 'true', from: TODAY });
    expect(stored.map((b) => b.date).sort()).toEqual([...dates]);
  });
}
