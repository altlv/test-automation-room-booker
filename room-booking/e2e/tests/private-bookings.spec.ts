import type { Page } from '@playwright/test';
import { expect, test, TODAY } from '../support/fixtures.ts';

// BR-17 on the pages: the tick in the form is what is stored, and others see "Private" instead of the title. Who may read
// what through the API is in pytest (tests/test_private_bookings.py). From the second review by three agents (VETTING.md).
const row = (page: Page, id: string) => page.locator(`[data-testid="booking-row"][data-booking-id="${id}"]`);

for (const tick of [true, false]) {
  test(`BR-17: a booking made with "Private" ${tick ? 'ticked is private' : 'left alone is not'}`, async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('book-room').click();
    await page.getByTestId('book-meeting-title').fill('Job interview');
    if (tick) await page.getByTestId('book-private').check();
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
    const [bo] = [await as('bo')];
    const [seen] = await bo.list({ from: TODAY }) as unknown as { private: boolean; title?: string }[];
    expect([seen.private, seen.title]).toEqual(tick ? [true, undefined] : [false, 'Job interview']);
  });
}

test('BR-17: "Private" can be ticked and unticked later, and another change leaves it as it was', async ({ page, signIn, as }) => {
  const [ada, bo] = [await as('ada'), await as('bo')];
  const held = await ada.book({ title: 'Job interview', date: '2027-01-05' });
  const change = async (what: () => Promise<void>) => {
    await row(page, held.id).getByTestId('edit-booking').click();
    await what();
    await page.getByTestId('edit-dialog-submit').click();
    await expect(page.getByRole('dialog')).toBeHidden();
    return (await bo.get(held.id)).title;
  };
  await signIn('ada', '#/bookings');
  expect(await change(() => page.getByTestId('edit-private').check())).toBeUndefined();
  await expect(row(page, held.id)).toContainText('Private');
  expect(await change(() => page.getByTestId('edit-meeting-title').fill('Second interview'))).toBeUndefined();
  expect(await change(() => page.getByTestId('edit-private').uncheck())).toBe('Second interview');
});

test('BR-17: the week view says "Private" to others, and the title to whoever may read it', async ({ page, signIn, as }) => {
  await (await as('ada')).book({ title: 'Job interview', private: true, date: '2027-01-05' });
  for (const [who, reads] of [['bo', 'Private'], ['cy', 'Job interview']] as const) {
    await signIn(who, '#/week?room=R-CEDAR&date=2027-01-05');
    await expect(page.getByTestId('week-booking')).toContainText(`09:00–10:00 ${reads}`);
    await page.context().clearCookies();
    await page.goto('about:blank');
  }
});

test('AUTH-08: an employee with the permission for all bookings can choose anybody as organizer', async ({ page, signIn, as }) => {
  const fran = await as('fran');
  expect((await fran.json('PATCH', '/users/U-BO', { permissions: ['bookings'] })).status).toBe(200);
  await signIn('bo', '#/find');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('book-room').click();
  await page.getByTestId('book-meeting-title').fill('For Ada');
  await page.getByTestId('book-organizer').selectOption({ label: 'Ada Lindqvist' });
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
  expect((await fran.list({ from: TODAY }) as unknown as { organizerId: string; createdBy: string }[]).map((b) => [b.organizerId, b.createdBy])).toEqual([['U-ADA', 'U-BO']]);
});
