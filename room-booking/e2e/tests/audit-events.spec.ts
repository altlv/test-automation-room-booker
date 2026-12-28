import type { Page } from '@playwright/test';
import { expect, settled, test } from '../support/fixtures.ts';

// AUD-05: the audit log can be filtered by the kind of event, and says in words what happened.
const kinds = (page: Page) => page.getByTestId('audit-category');
const actions = (page: Page) => page.getByTestId('audit-action');
const search = (page: Page) => page.getByTestId('audit-submit').click();
const EVERY_KIND = ['Any', 'Bookings', 'Waitlist', 'Buildings and rooms', 'Accounts and permissions', 'Sign-in and keys', 'Help and support', 'Booking rules', 'Clean-up by the system'];

test.beforeEach(async ({ as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  await ada.book({ title: 'Planning' });
  expect((await fran.json('PATCH', '/rooms/R-ATLAS', { notes: 'New' })).status).toBe(200);
  expect((await ada.json('POST', '/me/tokens', { name: 'script' })).status).toBe(201);
});

test('choosing an event type shows only that kind, says how many, and stays after a reload and in the CSV', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  await signIn('aud', '#/audit');
  await expect(kinds(page).getByRole('option')).toHaveText(EVERY_KIND);
  await kinds(page).selectOption({ label: 'Buildings and rooms' });
  await search(page);
  const total = (await fran.json('GET', '/audit?limit=1')).body.total;
  const only = async () => {
    await expect(page.getByTestId('audit-row')).toHaveCount(1);
    await expect(page.getByTestId('audit-row')).toContainText('Room changed');
    await expect(page.getByTestId('audit-kind')).toHaveText('Buildings and rooms · ROOM_UPDATED');
    await expect(page.getByTestId('audit-count')).toHaveText(`Showing 1 of ${total}`);
    await expect(kinds(page)).toHaveValue('rooms');
  };
  await only();
  await page.reload();
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(kinds(page).locator('option:checked')).toHaveText('Buildings and rooms');
  const csv = await (await page.request.get((await page.getByTestId('audit-csv').getAttribute('href'))!)).text();
  expect(csv.trim().split('\n').slice(1).map((line) => line.split(',')[6])).toEqual(['rooms']);
});

test('an event type leaves only its own events to choose from; another type drops a choice that no longer fits', async ({ page, signIn }) => {
  await signIn('aud', '#/audit');
  await expect(actions(page).locator('optgroup')).toHaveCount(EVERY_KIND.length - 1);
  await kinds(page).selectOption('accounts');
  await expect(actions(page).getByRole('option')).toHaveText(['Any', 'Account created', 'Account changed']);
  await kinds(page).selectOption('security');
  await actions(page).selectOption({ label: 'API key issued' });
  await search(page);
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(page.getByTestId('audit-row')).toContainText('Ada Lindqvist');
  await expect(actions(page).locator('option:checked')).toHaveText('API key issued');
  await kinds(page).selectOption('bookings');
  await expect(actions(page)).toHaveValue('');
  await search(page);
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(page.getByTestId('audit-row')).toContainText('Booking created');
});

test('going back to "Any" keeps the chosen event', async ({ page, signIn }) => {
  await signIn('aud', '#/audit?category=rooms&action=ROOM_UPDATED');
  await expect(actions(page).getByRole('option', { name: 'Floor added' })).toHaveCount(1);
  await kinds(page).selectOption('');
  await expect(actions(page).locator('option:checked')).toHaveText('Room changed');
});

test('a link can name several types; the page shows them and keeps them for the next search', async ({ page, signIn }) => {
  await signIn('aud', '#/audit?category=rooms,bookings');
  await expect(page.getByTestId('audit-row')).toHaveCount(2);
  await expect(kinds(page).locator('option:checked')).toHaveText('Buildings and rooms, Bookings');
  await expect(actions(page).locator('optgroup')).toHaveCount(2);
  await page.getByTestId('audit-actor').fill('U-ADA');
  await search(page);
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(page.getByTestId('audit-row')).toContainText('Booking created');
});

test('searching before the types have arrived keeps the filter in use', async ({ page, signIn }) => {
  let answerNow = () => {};
  const held = new Promise<void>((resolve) => { answerNow = resolve; });
  await page.route('**/audit/event-types', async (route) => { await held; await route.continue(); });
  await signIn('aud', '#/audit?category=rooms');
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(kinds(page).locator('option:checked')).toHaveText('Buildings and rooms');            // a name, never the code behind it
  await page.getByTestId('audit-actor').fill('U-FRAN');
  await search(page);
  await expect(page).toHaveURL(/category=rooms.*actor=U-FRAN/);
  answerNow();
  await settled(page);
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(kinds(page)).toHaveValue('rooms');
});

test('NFR-11: in German the event and its type are German', async ({ page, signIn }) => {
  await signIn('aud', '#/audit?category=bookings');
  await page.getByTestId('language').selectOption('de');
  await expect(page.getByTestId('audit-row')).toContainText('Buchung erstellt');
  await expect(page.getByTestId('audit-kind')).toHaveText('Buchungen · BOOKING_CREATED');
  await expect(kinds(page).locator('option:checked')).toHaveText('Buchungen');
});

test('CAL-06: the history of a booking says in words what happened, not in codes', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const [held] = await ada.list({ mine: 'true' });
  expect((await ada.json('PATCH', `/bookings/${held.id}`, { title: 'Moved' })).status).toBe(200);
  await signIn('ada', '#/bookings');
  await page.getByTestId('booking-history').click();
  await expect(page.getByTestId('history-entry')).toContainText(['Booking created', 'Booking changed']);
  await expect(page.getByTestId('history-dialog-form')).not.toContainText('BOOKING_');
});
