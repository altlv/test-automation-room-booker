import { expect, settled, test } from '../support/fixtures.ts';

const TUESDAY = '2027-01-05';

test.describe('CAL-02: booking from a free area of the day view', () => {
  test('a click opens the dialog for that room at the nearest half hour, and booking it fills the slot', async ({ page, signIn, as }) => {
    await signIn('ada', `#/schedule?building=B-HQ&date=${TUESDAY}`);
    const free = page.locator('[data-testid="schedule-row"][data-room-id="R-CEDAR"]').getByTestId('schedule-free');
    await expect(free).toHaveCount(1);                                    // 07:00-20:00, nothing booked
    const box = (await free.boundingBox())!;
    const at = (minutes: number) => ({ x: (box.width * minutes) / (13 * 60), y: box.height / 2 });
    await free.click({ position: at(200) });                              // 10:20, nearest half hour 10:30
    await expect(page.getByRole('dialog')).toContainText('Cedar');
    await expect(page.getByTestId('book-start')).toHaveValue('10:30');
    await expect(page.getByTestId('book-date')).toHaveValue('05/01/2027');
    await page.getByTestId('book-meeting-title').fill('From the day view');
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('schedule-block')).toContainText('10:30 From the day view');
    const [stored] = await (await as('ada')).list({ mine: 'true', from: TUESDAY });
    expect([stored.roomId, stored.date, stored.start]).toEqual(['R-CEDAR', TUESDAY, '10:30']);
  });

  test('Enter on a free area opens the dialog at the start of that area', async ({ page, signIn, as }) => {
    await (await as('bo')).book({ date: TUESDAY, start: '09:00', end: '10:00' });
    await signIn('ada', `#/schedule?building=B-HQ&date=${TUESDAY}`);
    const after = page.locator('[data-testid="schedule-row"][data-room-id="R-CEDAR"]').getByTestId('schedule-free').nth(1);
    await after.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog')).toContainText('Cedar');
    await expect(page.getByTestId('book-start')).toHaveValue('10:00');
  });
});

test('CAL-04: My bookings lists own and invited bookings, upcoming and past, and nobody else\'s', async ({ page, signIn, as }) => {
  const [ada, bo] = [await as('ada'), await as('bo')];
  await ada.book({ title: 'Own, past', date: '2027-01-04' });
  await bo.book({ title: 'Invited, past', date: TUESDAY, attendees: ['U-ADA'] });
  await bo.book({ title: 'Invited, later', date: '2027-01-08', attendees: ['U-ADA'] });
  await bo.book({ title: 'Not for Ada', date: '2027-01-08', start: '11:00', end: '12:00' });
  await ada.book({ title: 'Own, later', date: '2027-01-07' });
  const { status } = await ada.json('POST', '/test/clock', { now: '2027-01-06T08:00' });
  expect(status).toBe(200);
  await signIn('ada', '#/bookings');
  const titles = page.getByTestId('booking-row').locator('td:nth-child(3)');
  await expect(titles).toHaveText(['Own, later', 'Invited, later']);
  await page.getByTestId('bookings-past').click();
  await expect(titles).toHaveText(['Own, past', 'Invited, past']);
  await settled(page);
});
