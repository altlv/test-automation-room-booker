import { expect, settled, test, TODAY, type Username } from '../support/fixtures.ts';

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

// TEST-04: tests (and people writing them) can address everything by a stable test ID, and every field has a name.
test.describe('TEST-04: test IDs and labels', () => {
  test.use({ profile: 'demo' });
  const PAGES: [Username, string[]][] = [
    ['ada', ['#/find', `#/schedule?building=B-HQ&date=${TODAY}`, `#/week?room=R-CEDAR&date=${TODAY}`, '#/floors', '#/bookings?view=all',
      '#/waitlist', '#/notifications', '#/workshops', '#/help', '#/settings']],
    ['fran', ['#/all?removed=shown', '#/approvals', '#/admin', '#/admin?section=floors', '#/admin?section=closures', '#/admin?section=waitlist', '#/admin?section=users', '#/reports', '#/audit', '#/support']],
  ];
  for (const [user, routes] of PAGES) {
    test(`every control and row on ${user}'s pages has a data-testid, every field a label`, async ({ page, signIn }) => {
      await signIn(user);
      const missing: string[] = [];
      let controls = 0;
      for (const route of routes) {
        await page.goto(`/${route}`);
        await expect(page.locator('main h2').first()).toBeVisible();
        await settled(page);
        const found = await page.evaluate(() => {
          const visible = (e: Element) => e.getClientRects().length > 0;
          const all = [...document.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, summary, tbody tr')].filter(visible);
          const fields = [...document.querySelectorAll<HTMLInputElement>('input, select, textarea')].filter(visible);
          return { count: all.length, bad: [...all.filter((e) => !e.dataset.testid).map((e) => `no test ID: ${e.outerHTML.slice(0, 80)}`),
            ...fields.filter((e) => !e.labels?.length && !e.getAttribute('aria-label')).map((e) => `no label: ${e.outerHTML.slice(0, 80)}`)] };
        });
        controls += found.count;
        missing.push(...found.bad.map((b) => `${route} ${b}`));
      }
      expect(controls, 'controls looked at').toBeGreaterThan(50);
      expect(missing).toEqual([]);
    });
  }
});
