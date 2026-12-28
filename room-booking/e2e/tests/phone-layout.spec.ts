import { expect, settled, test, TODAY, type Username } from '../support/fixtures.ts';

// NFR-09: usable from 360 px. The page itself never scrolls sideways; the day view scrolls inside its own box; table
// rows become cards. The first run found E-17: My bookings and Settings were wider than the phone.
const PAGES: [Username, string[]][] = [
  ['ada', ['#/find', `#/schedule?building=B-HQ&date=${TODAY}`, `#/week?room=R-CEDAR&date=${TODAY}`, '#/floors', '#/bookings?view=all',
    '#/waitlist', '#/notifications', '#/workshops', '#/help', '#/settings']],
  ['fran', ['#/all?removed=shown', '#/approvals', '#/admin', '#/admin?section=floors', '#/admin?section=waitlist', '#/admin?section=closures', '#/admin?section=users', '#/admin?section=settings', '#/reports', '#/audit', '#/support']],
];

test.describe('NFR-09: a 360 px wide phone', () => {
  test.use({ profile: 'demo', viewport: { width: 360, height: 740 } });

  for (const [user, routes] of PAGES) {
    test(`no page ${user} can open is wider than the screen`, async ({ page, signIn }) => {
      await signIn(user);
      const widths: Record<string, number> = {};
      const headings = new Set<string>();
      for (const route of routes) {
        await page.goto(`/${route}`);
        await expect(page.locator('main h2').first()).toBeVisible();
        await settled(page);
        headings.add(`${await page.locator('main h2').first().innerText()} ${await page.locator('main .segmented [aria-current]').allInnerTexts()}`);
        widths[route] = await page.evaluate(() => document.documentElement.scrollWidth);
      }
      expect(headings.size, 'every route opened its own page').toBe(routes.length);
      expect(Object.entries(widths).filter(([, width]) => width > 360)).toEqual([]);
    });
  }

  test('the day view scrolls sideways inside its own box', async ({ page, signIn }) => {
    await signIn('ada', `#/schedule?building=B-HQ&date=${TODAY}`);
    await expect(page.getByTestId('schedule-row')).toHaveCount(5);
    const box = page.getByTestId('schedule');
    await expect.poll(() => box.evaluate((e) => { e.scrollLeft = 200; return e.scrollLeft; })).toBe(200);
  });

  test('a booking is a card: its fields are stacked and labelled', async ({ page, signIn }) => {
    await signIn('ada', '#/bookings');
    const cells = page.getByTestId('booking-row').first().locator('td[data-label]');
    await expect(cells).toHaveCount(6);
    const fields = await cells.evaluateAll((all) => all.map((td) => {
      const r = td.getBoundingClientRect();
      return { left: Math.round(r.left), top: r.top, label: getComputedStyle(td, '::before').content };
    }));
    expect(new Set(fields.map((f) => f.left)).size, 'one column').toBe(1);
    expect(fields.map((f) => f.top)).toEqual(fields.map((f) => f.top).sort((a, b) => a - b));
    expect(new Set(fields.map((f) => f.top)).size, 'one field per line').toBe(6);
    expect(fields[1].label).toContain('Room');
  });

  // E-20: on a phone the header row is hidden, so each value has to carry its column's name.
  const TABLES: [Username, string, string][] = [
    ['ada', '#/find', 'room-results'], ['ada', '#/bookings', 'booking-list'], ['ada', '#/workshops', 'session-list'],
    ['ada', '#/help', 'support-table'], ['fran', '#/all', 'all-booking-list'], ['fran', '#/approvals', 'approval-list'],
    ['fran', '#/admin?section=rooms', 'admin-room-list'], ['fran', '#/admin?section=floors', 'floor-list'], ['fran', '#/admin?section=closures', 'closure-list'],
    ['fran', '#/admin?section=users', 'user-list'], ['fran', '#/reports', 'report-table'], ['fran', '#/audit', 'audit-list'],
    ['fran', '#/support', 'support-table'],
  ];
  for (const [user, route, table] of TABLES) {
    test(`every value in ${table} (${route}) shows its column name`, async ({ page, signIn }) => {
      await signIn(user, route);
      const list = page.getByTestId(table).first();
      await expect(list.locator('tbody tr').first()).toBeVisible();
      await expect.poll(() => list.evaluate((el) => {
        const heads = [...el.querySelectorAll('thead th')];
        const rows = [...el.querySelectorAll('tbody tr')];
        const wrong = rows.flatMap((tr) => [...tr.children].flatMap((td, i) => {
          if (heads[i].querySelector('.sr-only')) return [];                    // the actions column: its buttons name themselves
          const shown = getComputedStyle(td, '::before').content.replace(/^"|"$/g, '');
          return shown === heads[i].textContent ? [] : [`${heads[i].textContent}: ${shown}`];
        }));
        return { checked: rows.length > 0, wrong: [...new Set(wrong)] };
      })).toEqual({ checked: true, wrong: [] });
    });
  }
});
