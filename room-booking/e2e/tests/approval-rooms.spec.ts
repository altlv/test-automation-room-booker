import type { Page } from '@playwright/test';
import { expect, test, TODAY } from '../support/fixtures.ts';

// ROOM-07 and BR-18 (a room that needs approval) and ROOM-11 (available for booking) on the pages the third review found
// untested (VETTING.md). The server is asked after every action.
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const adminRow = (page: Page, id: string) => page.locator(`[data-testid="admin-room-row"][data-room-id="${id}"]`);
const foundRow = (page: Page, id: string) => page.locator(`[data-testid="room-row"][data-room-id="${id}"]`);
const tile = (page: Page, id: string) => page.locator(`[data-testid="floor-room"][data-room-id="${id}"]`);

test('ROOM-07: "needs approval" is saved when ticked, kept when something else changes, and gone when unticked', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  const stored = async (id: string) => (await fran.json('GET', `/rooms/${id}`)).body;
  await signIn('fran', '#/admin?section=rooms');
  await adminRow(page, 'R-CEDAR').getByTestId('edit-room').click();
  await page.getByTestId('room-approval').check();
  await save(page, 'room-dialog');
  await expect.poll(async () => (await stored('R-CEDAR')).policies.requiresApproval).toBe(true);

  await adminRow(page, 'R-AURORA').getByTestId('edit-room').click();
  await expect(page.getByTestId('room-approval')).toBeChecked();
  await page.getByTestId('room-notes-field').fill('Coffee machine next door');
  await save(page, 'room-dialog');
  await expect.poll(async () => (await stored('R-AURORA')).notes).toBe('Coffee machine next door');
  expect((await stored('R-AURORA')).policies.requiresApproval).toBe(true);

  await adminRow(page, 'R-AURORA').getByTestId('edit-room').click();
  await page.getByTestId('room-approval').uncheck();
  await save(page, 'room-dialog');
  await expect.poll(async () => (await stored('R-AURORA')).policies.requiresApproval).toBe(false);
});

test('ROOM-07, BR-18: an employee finds the approval room free, is told it needs approval, and asks for it', async ({ page, signIn, as }) => {
  await signIn('ada', `#/floors?buildingId=B-NORTH&date=${TODAY}&start=11:00&end=12:00`);
  await expect(tile(page, 'R-AURORA')).toHaveAttribute('data-status', 'free');
  await page.goto(`#/find?buildingId=B-NORTH&date=${TODAY}&start=11:00&end=12:00`);
  await page.getByTestId('search-building').selectOption('B-NORTH');
  await page.getByTestId('search-start').selectOption('11:00');
  await page.getByTestId('search-end').selectOption('12:00');
  await page.getByTestId('search-submit').click();
  await expect(foundRow(page, 'R-AURORA').getByTestId('room-status')).toHaveText('Free');
  await foundRow(page, 'R-AURORA').getByTestId('book-room').click();
  await expect(page.getByTestId('book-dialog')).toContainText(/approval/i);
  await page.getByTestId('book-meeting-title').fill('Board prep');
  await save(page, 'book-dialog');
  await expect(page.getByTestId('toast')).toContainText('Aurora boardroom');
  const mine = await (await as('ada')).list({ mine: 'true', from: TODAY });
  expect(mine.map((b) => [b.roomId, b.start, b.title, b.status])).toEqual([['R-AURORA', '11:00', 'Board prep', 'pending']]);
});

test('ROOM-11, BR-26: a room switched off is not offered on Find a room, the floor view or the week view, booked or not', async ({ page, signIn, as }) => {
  await (await as('bo')).book({ roomId: 'R-CEDAR', start: '10:00', end: '11:00' });
  expect((await (await as('fran')).json('PATCH', '/rooms/R-CEDAR', { bookable: false })).status).toBe(200);
  await signIn('ada', '#/find');
  for (const [start, end] of [['10:00', '11:00'], ['14:00', '15:00']] as const) {          // Bo's hour until his booking moved to Ember, and a free one
    await page.getByTestId('search-start').selectOption(start);
    await page.getByTestId('search-end').selectOption(end);
    await page.getByTestId('search-submit').click();
    await expect(page.getByTestId('search-start')).toHaveValue(start);
    await expect(foundRow(page, 'R-CEDAR').getByTestId('room-status')).toHaveText('Not available for booking');
    await expect(foundRow(page, 'R-CEDAR').getByRole('button')).toHaveCount(0);              // neither Book nor Join waitlist
    await expect(foundRow(page, 'R-BOREAL').getByTestId('book-room')).toBeVisible();          // the others are not affected
  }
  await page.goto(`#/floors?buildingId=B-HQ&date=${TODAY}&start=14:00&end=15:00`);
  await expect(tile(page, 'R-EMBER')).toHaveAttribute('data-status', 'free');
  await expect(tile(page, 'R-CEDAR')).not.toHaveAttribute('data-status', 'free');
  await expect(tile(page, 'R-CEDAR')).toHaveAttribute('aria-disabled', 'true');
  await page.goto(`#/week?room=R-CEDAR&date=${TODAY}`);
  await expect(page.locator(`[data-testid="week-day"][data-date="${TODAY}"]`).getByTestId('week-off')).toHaveText('Not available for booking from 04/01/2027 08:00');
  await expect(page.locator('[data-testid="week-day"][data-date="2027-01-05"]').getByTestId('week-unavailable')).toHaveText('Not available for booking');
});
