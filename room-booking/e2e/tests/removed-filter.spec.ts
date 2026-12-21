import type { Page } from '@playwright/test';
import { expect, test, TODAY, type ApiUser } from '../support/fixtures.ts';

// VIEW-03a: All bookings (facilitators: admin, auditor) hides removed bookings (cancelled, released, rejected) by
// default, says how many it hides, and shows them when "Show removed" is ticked. Removal is a soft delete: the rows
// stay in the database, so the page must hide them by asking the server for live statuses only.
const rows = (page: Page) => page.getByTestId('all-booking-list').getByTestId('booking-row');
const ids = (page: Page) => rows(page).evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.bookingId).sort());

/** One booking in every status the filter cares about, made through the real API rules. */
async function everyStatus(as: (u: 'ada' | 'cy' | 'fran') => Promise<ApiUser>) {
  const [ada, cy, fran] = [await as('ada'), await as('cy'), await as('fran')];
  const active = await ada.book({ roomId: 'R-CEDAR', start: '09:00', end: '10:00', title: 'Stays active' });
  const cancelled = await ada.book({ roomId: 'R-BOREAL', start: '09:00', end: '10:00', title: 'Gets cancelled' });
  await ada.cancel(cancelled.id);
  const pending = await cy.book({ roomId: 'R-AURORA', start: '10:00', end: '11:00', title: 'Waits for approval' });
  const rejected = await cy.book({ roomId: 'R-AURORA', start: '12:00', end: '13:00', title: 'Gets rejected' });
  expect(pending.status).toBe('pending');
  expect((await fran.json('POST', `/bookings/${rejected.id}/reject`, { reason: 'Board meeting' })).status).toBe(200);
  // A no-show: starts 08:15, nobody checks in, the clock moves past the check-in window and the release job runs.
  const released = await ada.book({ roomId: 'R-ATLAS', start: '08:15', end: '09:00', title: 'Nobody shows up' });
  expect((await fran.json('POST', '/test/clock', { advanceMinutes: 30 })).status).toBe(200);
  expect((await fran.json('POST', '/test/jobs/release-no-shows/run')).status).toBe(200);
  const statuses = Object.fromEntries(await Promise.all([active, cancelled, pending, rejected, released].map(async (b) => [b.id, (await fran.get(b.id)).status])));
  expect(Object.values(statuses).sort()).toEqual(['active', 'cancelled', 'pending', 'rejected', 'released']);
  return { live: [active.id, pending.id].sort(), removed: [cancelled.id, rejected.id, released.id].sort() };
}

test.describe('All bookings: removed entries', () => {
  test('hidden by default: only live bookings are listed, the count of hidden ones is shown, and the server was asked for live statuses', async ({ page, signIn, as }) => {
    const data = await everyStatus(as);
    const listCall = page.waitForRequest((r) => r.url().includes('/api/v1/bookings?') && !r.url().includes('limit=1'));
    await signIn('fran', '#/all');
    const url = new URL((await listCall).url());
    expect(url.searchParams.get('status')).toBe('pending,active,checked_in');
    await expect(rows(page)).toHaveCount(2);
    await expect.poll(() => ids(page)).toEqual(data.live);
    await expect(page.getByTestId('all-hidden-removed')).toHaveText('3 removed bookings are hidden. Tick "Show removed" to see them.');
    await expect(page.getByTestId('all-show-removed')).not.toBeChecked();
  });

  test('ticking "Show removed" lists all five, keeps the choice in the address and after a reload', async ({ page, signIn, as }) => {
    const data = await everyStatus(as);
    await signIn('fran', '#/all');
    await expect(rows(page)).toHaveCount(2);
    await page.getByTestId('all-show-removed').check();
    await expect(page).toHaveURL(/removed=shown/);
    await expect(rows(page)).toHaveCount(5);
    await expect.poll(() => ids(page)).toEqual([...data.live, ...data.removed].sort());
    await expect(page.getByTestId('all-hidden-removed')).toBeHidden();
    await page.reload();
    await expect(page.getByTestId('all-show-removed')).toBeChecked();
    await expect(rows(page)).toHaveCount(5);
    await page.getByTestId('all-show-removed').uncheck();
    await expect(rows(page)).toHaveCount(2);
    await expect(page).not.toHaveURL(/removed=shown/);
  });

  test('choosing a status is the whole filter: the toggle is disabled and "Cancelled" lists the cancelled one', async ({ page, signIn, as }) => {
    await everyStatus(as);
    await signIn('fran', '#/all');
    await page.getByTestId('all-status').selectOption('cancelled');
    await expect(page.getByTestId('all-show-removed')).toBeDisabled();
    await page.getByTestId('all-submit').click();
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page)).toContainText('Gets cancelled');
    await expect(page.getByTestId('all-hidden-removed')).toBeHidden();
  });

  test('no removed bookings: no "hidden" note at all', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ title: 'Only live' });
    await signIn('fran', '#/all');
    await expect(rows(page)).toHaveCount(1);
    await expect(page.getByTestId('all-total')).toHaveText('1 bookings match');
    await expect(page.getByTestId('all-hidden-removed')).toBeHidden();
  });

  test('exactly one removed booking uses the singular message', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'Live' });
    await ada.cancel((await ada.book({ roomId: 'R-DUNE', title: 'Gone' })).id);
    await signIn('fran', '#/all');
    await expect(page.getByTestId('all-hidden-removed')).toHaveText('1 removed booking is hidden. Tick "Show removed" to see it.');
  });

  test('the auditor gets the same filter, read-only', async ({ page, signIn, as }) => {
    await everyStatus(as);
    await signIn('aud', '#/all');
    await expect(rows(page)).toHaveCount(2);
    await expect(page.getByTestId('cancel-booking')).toHaveCount(0);
    await page.getByTestId('all-show-removed').check();
    await expect(rows(page)).toHaveCount(5);
  });

  test('an attendee has no All bookings page; through the API they see others\' bookings without private titles and cannot cancel them', async ({ page, signIn, as }) => {
    const bo = await as('bo');
    const secret = await bo.book({ title: 'Salary review', private: true });
    await signIn('ada', '#/all');
    await expect(page.getByTestId('all-booking-list')).toHaveCount(0);
    await expect(page.getByTestId('nav').getByRole('link', { name: 'All bookings' })).toHaveCount(0);
    const ada = await as('ada');
    const seen = (await ada.list({ from: TODAY })).find((b) => b.id === secret.id);
    expect(seen?.organizerId).toBe('U-BO');
    expect(seen).not.toHaveProperty('title');
    const { status, body } = await ada.json('POST', `/bookings/${secret.id}/cancel`, {}, { 'If-Match': `"${secret.version}"` });
    expect([status, body.error.code]).toEqual([403, 'FORBIDDEN']);
    expect((await bo.get(secret.id)).status).toBe('active');
  });
});
