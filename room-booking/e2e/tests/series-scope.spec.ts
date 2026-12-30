import type { Page } from '@playwright/test';
import { expect, test, type ApiUser } from '../support/fixtures.ts';

// REC-03 on the pages: one date of a series, this and the later ones, or all still to come. Until 2026-12-30 the pages
// could only do the first (E-59, found by the requirements reviewer).
type Occurrence = { id: string; date: string; title: string; start: string; status: string };
const DATES = ['2027-01-05', '2027-01-12', '2027-01-19'];

async function weekly(user: ApiUser) {
  const { status, body } = await user.json('POST', '/series', { roomId: 'R-CEDAR', title: 'Weekly', attendeeCount: 2, date: DATES[0], start: '09:00', end: '10:00',
    requestKey: 'weekly', recurrence: { frequency: 'weekly', weekdays: [1], count: 3 }, mode: 'all_or_nothing' });
  expect(status, JSON.stringify(body)).toBe(201);
  return (body.bookings as Occurrence[]).sort((a, b) => a.date.localeCompare(b.date));
}
const row = (page: Page, id: string) => page.locator(`[data-testid="booking-row"][data-booking-id="${id}"]`);
const now = async (user: ApiUser, made: Occurrence[]) => Promise.all(made.map(async (b) => await user.get(b.id) as unknown as Occurrence));

for (const [scope, cancelled] of [['one', [1]], ['following', [1, 2]], ['all', [0, 1, 2]]] as const) {
  test(`REC-03: cancelling the second of three dates with "${scope}" cancels exactly ${cancelled.length}`, async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const made = await weekly(ada);
    await signIn('ada', '#/bookings');
    await row(page, made[1].id).getByTestId('cancel-booking').click();
    await page.getByTestId('series-scope').selectOption(scope);
    await page.getByTestId('cancel-dialog-submit').click();
    await expect(row(page, made[1].id)).toBeHidden();
    expect((await now(ada, made)).map((b) => b.status)).toEqual([0, 1, 2].map((i) => ((cancelled as readonly number[]).includes(i) ? 'cancelled' : 'active')));
  });
}

test('REC-03: changing the time of this and the later dates leaves the first alone, and each keeps its own title', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const made = await weekly(ada);
  expect((await ada.json('PATCH', `/bookings/${made[2].id}`, { title: 'With guests' })).status).toBe(200);
  await signIn('ada', '#/bookings');
  await row(page, made[1].id).getByTestId('edit-booking').click();
  await page.getByTestId('edit-start').selectOption('09:15');
  await page.getByTestId('series-scope').selectOption('following');
  await page.getByTestId('edit-dialog-submit').click();
  await expect(page.getByTestId('toast')).toHaveText('Changed 2 dates');
  expect((await now(ada, made)).map((b) => [b.date, b.start, b.title])).toEqual(
    [[DATES[0], '09:00', 'Weekly'], [DATES[1], '09:15', 'Weekly'], [DATES[2], '09:15', 'With guests']]);
});

test('REC-03: a new date for several bookings at once is refused, and nothing changes', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const made = await weekly(ada);
  await signIn('ada', '#/bookings');
  await row(page, made[0].id).getByTestId('edit-booking').click();
  await page.getByTestId('edit-date').fill('06/01/2027');
  await page.getByTestId('series-scope').selectOption('all');
  await page.getByTestId('edit-dialog-submit').click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('date cannot be changed for several occurrences at once');
  expect((await now(ada, made)).map((b) => b.date)).toEqual(DATES);
});

test('REC-03: a single booking has no such choice', async ({ page, signIn, as }) => {
  const single = await (await as('ada')).book({ start: '15:00', end: '16:00' });
  await signIn('ada', '#/bookings');
  await row(page, single.id).getByTestId('cancel-booking').click();
  await expect(page.getByTestId('cancel-reason')).toBeVisible();
  await expect(page.getByTestId('series-scope')).toHaveCount(0);
});
