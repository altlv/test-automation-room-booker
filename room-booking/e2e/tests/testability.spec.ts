import { expect, settled, test } from '../support/fixtures.ts';

// TEST-10: <html data-pending-requests> is what settled() waits on. If it stopped counting, settled() would return
// at once and every check that relies on it would quietly become a one-shot read again, so the hook has its own test.
test.describe('TEST-10: requests in flight', () => {
  test('the count rises while an API call is held and falls back to 0 when it answers', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await settled(page);
    let release!: () => void;
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/api/v1/bookings?*', async (route) => { await held; await route.continue(); });
    await page.goto('/#/bookings');
    await expect(page.locator('html')).toHaveAttribute('data-pending-requests', /^[1-9]\d*$/);
    await expect(page.getByTestId('booking-row')).toHaveCount(0);
    release();
    await settled(page);
    await expect(page.getByRole('heading', { name: 'My bookings' })).toBeVisible();
  });

  test('a failed API call still counts down', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.route('**/api/v1/bookings?*', (route) => route.fulfill({ status: 500, contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'INTERNAL', message: 'Planted failure', requestId: 'test' } }) }));
    await page.goto('/#/bookings');
    await settled(page);
  });
});
