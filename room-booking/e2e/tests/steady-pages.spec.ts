// VIEW-18: what arrives late never moves a button or field that is already on the page (E-50). Every answer of the server is
// held back for a while, each for a different time, and the position of every control is watched while the page fills.
import { test, expect } from '../support/fixtures.ts';

const PAGES = ['find', 'schedule', 'week', 'floors', 'bookings', 'waitlist', 'workshops', 'all', 'approvals', 'reports', 'support', 'audit',
  'admin?section=floors', 'admin?section=rooms', 'admin?section=closures', 'admin?section=waitlist', 'admin?section=users',
  'admin?section=configuration', 'notifications', 'help', 'settings'];

type Watched = Window & { moved: Record<string, number>; watched: number };

for (const address of PAGES) {
  test(`VIEW-18: nothing moves under the mouse while ${address} loads`, async ({ page, signIn, request, as }) => {
    // Demo data and a place on a waitlist, so every page has something on it.
    expect((await request.post('/api/v1/test/reset?profile=demo')).ok()).toBe(true);
    const slot = { roomId: 'R-DUNE', date: '2027-01-07', start: '15:00', end: '16:00' };
    expect((await (await as('bo')).json('POST', '/bookings', { ...slot, title: 'Taken', attendeeCount: 2, requestKey: 'taken' })).status).toBe(201);
    expect((await (await as('fran')).json('POST', '/waitlist', slot)).status).toBe(201);
    let answers = 0;
    await page.route('**/api/v1/**', async (route) => {
      const wait = 120 * (++answers % 5 + 1);
      const response = await route.fetch();
      await new Promise((resolve) => { setTimeout(resolve, wait); });
      await route.fulfill({ response });
    });
    await page.addInitScript(() => {
      const w = window as unknown as Watched;
      const last = new Map<Element, number>();
      w.moved = {};
      w.watched = 0;
      setInterval(() => {
        for (const control of document.querySelectorAll<HTMLElement>('#main button, #main input, #main select, #main a')) {
          const box = control.getBoundingClientRect();
          if (!box.height) continue;
          const top = box.top + scrollY;
          const before = last.get(control);
          if (before !== undefined && Math.abs(top - before) > 8) w.moved[control.dataset.testid || control.id || control.textContent || '?'] = Math.round(top - before);
          last.set(control, top);
        }
        w.watched = last.size;
      }, 20);
    });
    await signIn('fran', `#/${address}`);
    // Quiet for a while, not just between two requests.
    await page.waitForFunction(() => {
      const w = window as unknown as { quietSince?: number };
      if (document.documentElement.dataset.pendingRequests !== '0') w.quietSince = undefined;
      else w.quietSince ??= performance.now();
      return w.quietSince !== undefined && performance.now() - w.quietSince > 400;
    });
    expect(new URL(page.url()).hash).toBe(`#/${address}`);
    const seen = await page.evaluate(() => { const w = window as unknown as Watched; return { moved: w.moved, watched: w.watched }; });
    expect(seen.watched).toBeGreaterThan(0);
    expect(seen.moved).toEqual({});
  });
}
