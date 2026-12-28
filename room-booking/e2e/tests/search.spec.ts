import { readFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures.ts';

// SRCH-08: search by name or title, on every list that has it. The forgiving part is checked with the same examples as the
// server's (tests/match_cases.json); here also on the page's own copy, as the browser runs it.
const examples = JSON.parse(readFileSync(new URL('../../tests/match_cases.json', import.meta.url), 'utf-8')) as
  { entries: string[]; cases: { why: string; text: string; found: string[]; similar: boolean }[] };
const titles = (page: Page) => page.getByTestId('booking-row').getByRole('cell').nth(2);
const SIMILAR = 'No exact match. Showing similar names.';

test('the page finds the same entries as the server for every shared example', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await expect.poll(() => page.evaluate(async ({ entries, cases }) => {
    const { find } = await import('/static/js/match.js' as string);
    return cases.map((c) => { const { items, similar } = find(entries.map((e) => [e, e]), c.text); return { why: c.why, found: items, similar }; });
  }, examples)).toEqual(examples.cases.map(({ why, found, similar }) => ({ why, found, similar })));
});

test('Find a room: by name, with a typing mistake, and a name nobody has', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  const names = page.getByTestId('room-row').locator('strong');
  await page.getByTestId('search-name').fill('atlas');
  await page.getByTestId('search-name').press('Enter');
  await expect(names).toHaveText(['Atlas']);
  await expect(page.getByTestId('search-similar')).toHaveCount(0);
  await page.getByTestId('search-name').fill('atals');
  await page.getByTestId('search-submit').click();
  await expect(page.getByTestId('search-similar')).toHaveText(SIMILAR);
  await expect(names).toHaveText(['Atlas']);
  await page.getByTestId('search-name').fill('zzzz');
  await page.getByTestId('search-submit').click();
  await expect(page.getByTestId('no-rooms')).toBeVisible();
});

test('My bookings: the search stays when switching lists, after a reload and after cancelling', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  for (const [title, date, start, end] of [['Sprint planning', '2027-01-05', '10:00', '11:00'], ['Sprint review', '2027-01-06', '10:00', '11:00'], ['Budget', '2027-01-07', '10:00', '11:00']]) {
    await ada.book({ roomId: 'R-CEDAR', title, date, start, end });
  }
  await signIn('ada', '#/bookings');
  await expect(page.getByTestId('booking-row')).toHaveCount(3);
  await page.getByTestId('bookings-search').fill('sprimt');
  await page.getByTestId('bookings-search-submit').click();
  await expect(page.getByTestId('booking-row')).toHaveCount(2);
  await expect(page.getByTestId('bookings-similar')).toHaveText(SIMILAR);
  await expect(page.getByTestId('bookings-similar')).toBeVisible();          // the text is in the page either way
  await page.reload();
  await expect(page.getByTestId('bookings-search')).toHaveValue('sprimt');
  await expect(page.getByTestId('booking-row')).toHaveCount(2);
  await page.getByTestId('booking-row').filter({ hasText: 'Sprint planning' }).getByTestId('cancel-booking').click();
  await page.getByTestId('cancel-dialog-submit').click();
  await expect(titles(page)).toContainText('Sprint review');
  await expect(page.getByTestId('booking-row')).toHaveCount(1);              // Budget has not come back
  await page.getByTestId('bookings-all').click();
  await expect(page.getByTestId('bookings-search')).toHaveValue('sprimt');
  await expect(page.getByTestId('booking-row')).toHaveCount(2);              // the cancelled one is in this list
});

test('All bookings: search together with the other filters, counted', async ({ page, signIn, as }) => {
  await (await as('ada')).book({ roomId: 'R-CEDAR', title: 'Sprint planning', date: '2027-01-05', start: '10:00', end: '11:00' });
  await (await as('bo')).book({ roomId: 'R-ATLAS', title: 'Sprint review', date: '2027-01-05', start: '10:00', end: '11:00' });
  await (await as('bo')).book({ roomId: 'R-ATLAS', title: 'Budget', date: '2027-01-06', start: '10:00', end: '11:00' });
  await signIn('fran', '#/all');
  await page.getByTestId('all-search').fill('sprint');
  await page.getByTestId('all-organizer').selectOption('U-BO');
  await page.getByTestId('all-submit').click();
  await expect(page.getByTestId('booking-row')).toHaveCount(1);
  await expect(page.getByTestId('booking-row')).toContainText('Sprint review');
  await expect(page.getByTestId('all-total')).toHaveText('Showing 1 of 3');
  await expect(page.getByTestId('all-similar')).toBeHidden();
});

for (const [section, search, typed, row, expected, count] of [
  ['floors', 'floor-search', 'quaside', 'floor-row', 'Quayside', 'Showing 1 of 8'],
  ['rooms', 'admin-room-search', 'boreel', 'admin-room-row', 'Boreal', 'Showing 1 of 9'],
  ['users', 'user-search', 'marsch', 'user-row', 'Bo Marsh', 'Showing 1 of 5'],
] as const) {
  test(`Admin ${section}: a misspelled name filters while typing, and the count follows`, async ({ page, signIn }) => {
    await signIn('fran', `#/admin?section=${section}`);
    await page.getByTestId(search).fill(typed);
    await expect(page.getByTestId(row)).toHaveCount(1);
    await expect(page.getByTestId(row)).toContainText(expected);
    await expect(page.getByTestId(search.replace('-search', '-count'))).toHaveText(count);
    await expect(page.getByTestId(search.replace('-search', '-similar'))).toHaveText(SIMILAR);
    await expect(page.getByTestId(search.replace('-search', '-similar'))).toBeVisible();
    await page.getByTestId(search).fill('');
    await expect(page.getByTestId(search.replace('-search', '-similar'))).toBeHidden();
    await expect.poll(() => page.getByTestId(row).count()).toBeGreaterThan(1);
  });
}
