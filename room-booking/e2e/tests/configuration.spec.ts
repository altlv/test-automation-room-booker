import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures.ts';

// CONF-01 and CONF-02: the facility team changes booking rules and opening hours in the app, and the other pages follow.
const save = (page: Page, dialog: string) => page.getByTestId(`${dialog}-submit`).click();
const building = (page: Page, id: string) => page.locator(`[data-testid="building-row"][data-building-id="${id}"]`);

test('CONF-01: a changed rule is stored, holds at once for others, and can be put back', async ({ page, signIn, as }) => {
  const [fran, ada] = [await as('fran'), await as('ada')];
  await signIn('fran', '#/admin?section=settings');
  await expect(page.getByTestId('rule-maxDurationMinutes')).toHaveValue('870');
  await page.getByTestId('rule-maxDurationMinutes').fill('120');
  await page.getByTestId('rule-horizonDays').fill('30');
  await page.getByTestId('rules-save').click();
  await expect(page.getByTestId('toast')).toHaveText('Saved');
  expect((await fran.json('GET', '/settings')).body.rules).toEqual({ maxDurationMinutes: 120, horizonDays: 30, approvalAbove: 12, quotaActiveBookings: 10, quotaDailyMinutes: 870 });
  const long = await ada.json('POST', '/bookings', { roomId: 'R-CEDAR', title: 'Long', attendeeCount: 1, date: '2027-01-05', start: '10:00', end: '12:15', requestKey: 'long' });
  expect(long.body.error.code).toBe('DURATION_TOO_LONG');
  await page.getByTestId('nav-find').click();
  await page.getByTestId('find-time-toggle').click();
  await expect(page.getByTestId('ft-duration').getByRole('option').last()).toHaveText('2 h');            // the search offers no longer ones

  await page.goto('/#/admin?section=settings');
  await page.getByTestId('rules-reset').click();
  await page.getByTestId('rules-reset-confirm-close').click();
  expect((await fran.json('GET', '/settings')).body.rules.horizonDays).toBe(30);                          // changed my mind
  await page.getByTestId('rules-reset').click();
  await save(page, 'rules-reset-confirm');
  await expect(page.getByTestId('rule-horizonDays')).toHaveValue('60');
  expect((await fran.json('GET', '/settings')).body.rules).toEqual((await fran.json('GET', '/settings')).body.defaults);
});

for (const width of [1100, 360]) {
  test(`CONF-01: at ${width} px every rule has its own line, with its explanation beside or under it`, async ({ page, signIn }) => {
    await page.setViewportSize({ width, height: 900 });
    await signIn('fran', '#/admin?section=settings');
    await expect(page.getByTestId('rule-row')).toHaveCount(5);
    const boxes = await page.getByTestId('rule-row').evaluateAll((rows) => rows.map((r) => { const b = r.getBoundingClientRect(); return [b.top, b.bottom]; }));
    for (const [i, [top]] of boxes.slice(1).entries()) expect(top).toBeGreaterThanOrEqual(boxes[i][1]);
    const left = await page.getByTestId('rule-row').getByRole('spinbutton').evaluateAll((fields) => fields.map((f) => Math.round(f.getBoundingClientRect().left)));
    expect(new Set(left).size).toBe(1);                                                       // the fields stand under each other
  });
}

test('CONF-01: a value that is not allowed is refused with the reason, and nothing changes', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=settings');
  for (const [rule, value, reason] of [['horizonDays', '0', 'horizonDays must be a whole number from 1 to 365'], ['quotaDailyMinutes', '60', 'quotaDailyMinutes must be at least maxDurationMinutes'], ['approvalAbove', '', 'approvalAbove must be a whole number']]) {
    const before = await page.getByTestId(`rule-${rule}`).inputValue();
    await page.getByTestId(`rule-${rule}`).fill(value);
    await page.getByTestId('rules-save').click();
    await expect(page.getByTestId('rules-error')).toContainText(reason);
    await page.getByTestId(`rule-${rule}`).fill(before);
  }
  const { rules, defaults } = (await (await as('fran')).json('GET', '/settings')).body;
  expect(rules).toEqual(defaults);
});

test('CONF-02: longer opening hours can be booked from the other pages right away', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=settings');
  await expect(building(page, 'B-HQ')).toContainText('Mon–Fri 07:00–21:30');
  await building(page, 'B-HQ').getByTestId('edit-building').click();
  await page.getByTestId('building-name').fill('Harbour House');
  await page.getByTestId('hours-tue-open').selectOption('06:00');
  await page.getByTestId('hours-sat-open').selectOption('09:00');
  await page.getByTestId('hours-sat-close').selectOption('12:00');
  await save(page, 'building-dialog');
  await expect(building(page, 'B-HQ')).toContainText('Mon 07:00–21:30, Tue 06:00–21:30, Wed–Fri 07:00–21:30, Sat 09:00–12:00');
  const stored = (await (await as('fran')).json('GET', '/buildings/B-HQ')).body;
  expect([stored.name, stored.openingHours.tue, stored.openingHours.sat, stored.openingHours.sun]).toEqual(['Harbour House', ['06:00', '21:30'], ['09:00', '12:00'], null]);
  await page.getByTestId('nav-find').click();
  await expect(page.getByTestId('search-start').getByRole('option').first()).toHaveText('06:00');
  await expect(page.getByTestId('search-building').getByRole('option', { name: 'Harbour House' })).toHaveCount(1);
});

test('CONF-02: shorter hours name the bookings in the way; only confirming cancels them', async ({ page, signIn, as }) => {
  const held = await (await as('ada')).book({ title: 'Early', date: '2027-01-05', start: '07:00', end: '08:00' });
  await signIn('fran', '#/admin?section=settings');
  const shorten = async () => {
    await building(page, 'B-HQ').getByTestId('edit-building').click();
    await page.getByTestId('hours-tue-open').selectOption('08:00');
    await save(page, 'building-dialog');
    await expect(page.getByTestId('hours-confirm-intro')).toHaveText('1 booking(s) fall outside these hours and would be cancelled: Tue 5 Jan 07:00–08:00. The organizers are told.');
  };
  await shorten();
  await page.getByTestId('hours-confirm-close').click();
  expect((await (await as('ada')).get(held.id)).status).toBe('active');
  await shorten();
  await save(page, 'hours-confirm');
  await expect(building(page, 'B-HQ')).toContainText('Tue 08:00–21:30');
  expect((await (await as('ada')).get(held.id)).status).toBe('cancelled');
});

test('AUD-01: a changed rule can be found in the audit log', async ({ page, signIn, as }) => {
  expect((await (await as('fran')).json('PATCH', '/settings', { horizonDays: 90 })).status).toBe(200);
  await signIn('fran', '#/audit');
  await page.getByTestId('audit-entity').selectOption('configuration');
  await page.getByTestId('audit-submit').click();
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(page.getByTestId('audit-row')).toContainText('CONFIGURATION_CHANGED');
});
