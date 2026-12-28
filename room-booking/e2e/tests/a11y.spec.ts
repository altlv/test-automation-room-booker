import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, settled, test, TODAY, type Username } from '../support/fixtures.ts';

// NFR (accessibility): axe-core against WCAG 2.2 A and AA on every page each audience can open, with the demo data
// loaded, in English and German, and with dialogs open. axe finds roughly a third of WCAG problems; a manual check with
// a screen reader is still needed (see TEST-STRATEGY.md, "Not tested").
const WCAG = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

async function scan(page: Page, label: string) {
  const { violations } = await new AxeBuilder({ page: page as never }).withTags(WCAG).analyze();
  const summary = violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length} × ${v.nodes[0]?.target.join(' ')} — ${v.help}`);
  expect(summary, `${label}: axe violations`).toEqual([]);
}

async function open(page: Page, hash: string) {
  await page.goto(`/${hash}`);
  await expect(page.locator('main h2').first()).toBeVisible();
  await settled(page);
}

const PAGES: [Username, string][] = [
  ['ada', '#/find'], ['ada', `#/schedule?building=B-HQ&date=${TODAY}`], ['ada', `#/week?room=R-CEDAR&date=${TODAY}`],
  ['ada', '#/floors'], ['ada', '#/bookings'], ['ada', '#/waitlist'], ['ada', '#/notifications'], ['ada', '#/workshops'], ['ada', '#/settings'],
  ['fran', '#/all'], ['fran', '#/approvals'], ['fran', '#/admin'], ['fran', '#/admin?section=floors'], ['fran', '#/admin?section=waitlist'], ['fran', '#/admin?section=closures'], ['fran', '#/admin?section=users'], ['fran', '#/admin?section=settings'], ['fran', '#/reports'], ['fran', '#/audit'],
  ['aud', '#/all'], ['aud', '#/audit'],
];

test.describe('accessibility', { tag: '@a11y' }, () => {
  test.use({ profile: 'demo' });

  test('the sign-in page', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByTestId('signin-form')).toBeVisible();
    await scan(page, 'sign-in');
  });

  test('the sign-in page showing an error', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('signin-submit').click();
    await expect(page.getByTestId('signin-error')).not.toBeEmpty();
    await scan(page, 'sign-in error');
  });

  for (const [user, hash] of PAGES) {
    test(`${user} on ${hash.startsWith('#/admin') ? hash : hash.split('?')[0]}`, async ({ page, signIn }) => {
      await signIn(user, hash);
      await open(page, hash);
      await scan(page, `${user} ${hash}`);
    });
  }

  test('the booking dialog opened from the floor view', async ({ page, signIn }) => {
    await signIn('ada', `#/floors?buildingId=B-HQ&date=${TODAY}&start=17:00&end=18:00`);
    await page.locator('[data-testid="floor-room"][data-status="free"]').first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await scan(page, 'booking dialog');
  });

  test('the booking dialog showing a server error', async ({ page, signIn }) => {
    await signIn('ada', `#/floors?buildingId=B-HQ&date=${TODAY}&start=17:00&end=18:00`);
    await page.locator('[data-testid="floor-room"][data-room-id="R-DUNE"]').click();
    await page.getByTestId('book-attendees').fill('3');
    await page.getByTestId('book-meeting-title').fill('Too many');
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('book-dialog-error')).not.toBeEmpty();
    await scan(page, 'booking dialog error');
  });

  test('the floor view in flat layout and in German', async ({ page, signIn }) => {
    await signIn('ada', '#/floors');
    await page.getByTestId('floors-flat').check();
    await page.getByTestId('language').selectOption('de');
    await expect(page.locator('html')).toHaveAttribute('lang', 'de');
    await scan(page, 'floors flat de');
  });

  test('All bookings with removed bookings shown', async ({ page, signIn }) => {
    await signIn('fran', '#/all?removed=shown');
    await open(page, '#/all?removed=shown');
    await scan(page, 'all removed shown');
  });

  test('phone width: the attendee pages still pass', async ({ page, signIn }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    for (const hash of ['#/find', '#/floors', '#/bookings']) {
      await signIn('ada', hash);
      await open(page, hash);
      await scan(page, `phone ${hash}`);
    }
  });
});
