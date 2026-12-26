import type { Page } from '@playwright/test';
import { expect, settled, test, type Username } from '../support/fixtures.ts';

// VIEW-01 to VIEW-04: who sees which page and which action. The lists below are the page table in REQUIREMENTS.md 2.5
// written out (plus VIEW-08's floor view), not read from the app.
const EVERYONE = ['bookings', 'find', 'floors', 'help', 'schedule', 'settings', 'week', 'workshops'];
const ATTENDEE = [...EVERYONE, 'waitlist'].sort();
const ADMIN = [...ATTENDEE, 'admin', 'all', 'approvals', 'audit', 'reports', 'support'].sort();
const AUDITOR = [...EVERYONE, 'all', 'approvals', 'audit', 'reports'].sort();
const PAGES: [Username, string, string[]][] = [
  ['ada', 'employee', ATTENDEE], ['bo', 'employee', ATTENDEE], ['cy', 'assistant', ATTENDEE], ['fran', 'admin', ADMIN], ['aud', 'auditor', AUDITOR]];

const menu = (page: Page) => page.getByTestId('nav').getByRole('link')
  .evaluateAll((links) => links.map((a) => (a.getAttribute('href') ?? '').replace('#/', '')).sort());
const row = (page: Page, title: string) => page.getByTestId('booking-row').filter({ hasText: title });

for (const [user, role, expected] of PAGES) {
  test(`VIEW-01, VIEW-04: ${user} (${role}) gets exactly the pages of that role, each opens without a refused call, others fall back to Find a room`, async ({ page, signIn }) => {
    const refused: string[] = [];
    page.on('response', (r) => { if (r.status() >= 400) refused.push(`${r.status()} ${r.url()}`); });
    await signIn(user);
    expect(await menu(page)).toEqual(expected);
    for (const name of expected) {
      await page.goto(`/#/${name}`);
      await expect(page.getByTestId(`nav-${name}`)).toHaveAttribute('aria-current', 'page');
      await settled(page);
      await expect(page.getByRole('main').getByRole('heading', { level: 2 })).toBeVisible();
    }
    await page.goto('/#/notifications');                                                       // opened from the header, not the menu
    await expect(page.getByRole('main').getByRole('heading', { level: 2 })).toHaveText('Notifications');
    await settled(page);
    expect(refused).toEqual([]);
    for (const name of ADMIN.filter((n) => !expected.includes(n))) {
      await page.goto(`/#/${name}`);
      await expect(page.getByTestId('nav-find')).toHaveAttribute('aria-current', 'page');
      await expect(page.getByTestId('search-form')).toBeVisible();
    }
  });
}

test.describe('VIEW-02: only the actions the user may take', () => {
  test('an invited colleague may check in but not change or cancel; the organizer may do all three', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'Adas meeting', start: '09:00', end: '10:00', attendees: ['U-BO'] });
    expect((await ada.json('POST', '/test/clock', { now: '2027-01-04T08:50' })).status).toBe(200);       // CHK-01: check-in is open
    for (const [user, mayChange] of [['bo', 0], ['ada', 1]] as const) {
      await signIn(user, '#/bookings');
      await expect(row(page, 'Adas meeting').getByTestId('check-in')).toHaveCount(1);
      await expect(row(page, 'Adas meeting').getByTestId('edit-booking')).toHaveCount(mayChange);
      await expect(row(page, 'Adas meeting').getByTestId('cancel-booking')).toHaveCount(mayChange);
      await page.goto('about:blank');
    }
  });

  test('an assistant may change and cancel for the person who delegated to them', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ title: 'Adas meeting' });
    await signIn('cy', '#/bookings');
    await expect(row(page, 'Adas meeting').getByTestId('edit-booking')).toBeVisible();
    await expect(row(page, 'Adas meeting').getByTestId('cancel-booking')).toBeVisible();
  });

  test('VIEW-03: a facility admin may change and cancel anyone\'s booking, an auditor only reads it', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ title: 'Adas meeting' });
    for (const [user, count] of [['fran', 1], ['aud', 0]] as const) {
      await signIn(user, '#/all');
      await expect(row(page, 'Adas meeting')).toHaveCount(1);
      await expect(row(page, 'Adas meeting').getByTestId('edit-booking')).toHaveCount(count);
      await expect(row(page, 'Adas meeting').getByTestId('cancel-booking')).toHaveCount(count);
      await page.goto('about:blank');
    }
  });

  test('an auditor gets no Book, Join waitlist or free-area buttons', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ start: '09:00', end: '10:00' });
    for (const [user, some] of [['bo', true], ['aud', false]] as const) {
      await signIn(user, '#/find');
      await page.getByTestId('search-start').selectOption('09:00');
      await page.getByTestId('search-end').selectOption('10:00');
      await page.getByTestId('search-submit').click();
      await expect(page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('room-status')).toHaveText('Booked');
      expect(await page.getByTestId('book-room').count() > 0).toBe(some);
      await expect(page.getByTestId('join-waitlist')).toHaveCount(some ? 1 : 0);
      await page.goto('/#/schedule');
      await expect(page.getByTestId('schedule-block')).toHaveCount(1);
      expect(await page.getByTestId('schedule-free').count() > 0).toBe(some);
      await page.goto('about:blank');
    }
  });
});

test('NFR-11: changing the language also changes the role shown next to the name', async ({ page, signIn }) => {
  await signIn('fran');
  await expect(page.getByTestId('current-user')).toHaveText('Fran Duval · Facility admin');
  await page.getByTestId('language').selectOption('de');
  await expect(page.getByTestId('nav-find')).not.toHaveText('Find a room');
  await expect(page.getByTestId('current-user')).toContainText('Fran Duval');
  await expect(page.getByTestId('current-user')).not.toContainText('Facility admin');
});
