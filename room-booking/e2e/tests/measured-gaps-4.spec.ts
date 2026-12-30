import type { Page } from '@playwright/test';
import { expect, settled, test, TODAY } from '../support/fixtures.ts';

// Page rules that a fourth random sample of small bugs (seed 4, 2026-12-30) showed nobody checked. The name says which rule.
// Booking for someone else, the most serious of them, has a file of its own: book-for-others.spec.ts.
const room = (page: Page, id: string, list = 'room-row') => page.locator(`[data-testid="${list}"][data-room-id="${id}"]`);
const search = (page: Page) => page.getByRole('button', { name: 'Search' }).click();

test('BR-04: one person can book a room for themself alone', async ({ page, signIn, as }) => {
  await signIn('ada', '#/find');
  await search(page);
  await room(page, 'R-CEDAR').getByTestId('book-room').click();
  await page.getByTestId('book-meeting-title').fill('Quiet hour');
  await page.getByTestId('book-attendees').fill('2');
  await page.getByTestId('book-attendees').press('ArrowDown');               // the arrows must reach 1
  await expect(page.getByTestId('book-attendees')).toHaveValue('1');
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
  const mine = await (await as('ada')).list({ mine: 'true', from: TODAY });
  expect(mine.map((b) => [b.title, b.attendeeCount])).toEqual([['Quiet hour', 1]]);
});

for (const [day, now] of [['a Saturday', '2027-01-09T10:00'], ['a Sunday', '2027-01-10T10:00']]) {
  test(`BR-08: opened on ${day}, the search starts on the Monday after it`, async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/test/clock', { now })).status).toBe(200);
    await signIn('ada', '#/find');
    await expect(page.getByTestId('search-date')).toHaveValue('11/01/2027');
    await search(page);
    await expect(room(page, 'R-CEDAR').getByTestId('book-room')).toBeVisible();
  });
}

test('BR-18: a rejected request leaves the approvals list at once, and the other one stays', async ({ page, signIn, as }) => {
  const ada = await as('ada');
  const first = await ada.book({ roomId: 'R-EMBER', title: 'All hands', attendeeCount: 14, date: '2027-01-07' });
  const second = await ada.book({ roomId: 'R-EMBER', title: 'Town hall', attendeeCount: 14, date: '2027-01-08' });
  await signIn('fran', '#/approvals');
  await expect(page.getByTestId('approval-row')).toHaveCount(2);
  await page.locator(`[data-testid="approval-row"][data-booking-id="${first.id}"]`).getByTestId('reject').click();
  await page.getByTestId('reject-reason').fill('Reserved for training');
  await page.getByTestId('reject-dialog-submit').click();
  await expect(page.getByTestId('approval-row')).toHaveCount(1);
  await expect(page.getByTestId('approval-row')).toContainText('Town hall');
  await expect(page.getByTestId('approvals-count')).toHaveText('Showing 1 of 1');
  expect([(await ada.get(first.id)).status, (await ada.get(second.id)).status]).toEqual(['rejected', 'pending']);
});

test('ROOM-11: in Admin, only the room that is switched off is marked as not bookable', async ({ page, signIn, as }) => {
  expect((await (await as('fran')).json('PATCH', '/rooms/R-CEDAR', { bookable: false })).status).toBe(200);
  await signIn('fran', '#/admin?section=rooms');
  await expect(room(page, 'R-CEDAR', 'admin-room-row').getByTestId('room-not-bookable')).toBeVisible();
  await expect(page.getByTestId('room-not-bookable')).toHaveCount(1);
});

test('NFR-11: changing the language changes the fixed texts around the page too, and back', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  const fixed = [page.getByTestId('home-link'), page.getByTestId('skip-link'), page.getByTestId('sign-out')];
  for (const [language, texts] of [['de', ['Raumbuchung', 'Zum Inhalt springen', 'Abmelden']], ['en', ['Room Booking', 'Skip to content', 'Sign out']]] as const) {
    await page.getByTestId('language').selectOption(language);
    for (const [i, text] of texts.entries()) await expect(fixed[i]).toHaveText(text);
  }
});

test('AUD-03: a link to a filtered audit log shows the filter it was made with', async ({ page, signIn }) => {
  await signIn('aud', '#/audit?from=2027-01-04&to=2027-01-05&actor=U-ADA');
  await expect(page.getByTestId('audit-from')).toHaveValue('04/01/2027');
  await expect(page.getByTestId('audit-to')).toHaveValue('05/01/2027');
  await expect(page.getByTestId('audit-actor')).toHaveValue('U-ADA');
});

test('SUP-10: a request someone else changed is not closed; the new message is shown first', async ({ page, signIn, as }) => {
  const ada = await as('ada'), fran = await as('fran');
  const asked = (await ada.json('POST', '/support/requests', { topic: 'ROOM', roomId: 'R-CEDAR', subject: 'Lamp', message: 'Broken', requestKey: 'lamp' })).body;
  await signIn('ada', `#/help?id=${asked.id}`);
  await expect(page.getByTestId('support-message')).toHaveCount(1);
  expect((await fran.json('POST', `/support/requests/${asked.id}/messages`, { message: 'Which lamp?' })).status).toBe(200);
  await page.getByTestId('support-close').click();
  await page.getByTestId('support-close-confirm-submit').click();
  await expect(page.getByTestId('support-changed')).toBeVisible();
  await expect(page.getByTestId('support-message').last()).toContainText('Which lamp?');
  expect((await ada.json('GET', `/support/requests/${asked.id}`)).body.status).toBe('answered');
});

test('SUP-02: in a conversation, only the messages of the facility team are marked as theirs', async ({ page, signIn, as }) => {
  const ada = await as('ada'), fran = await as('fran');
  const asked = (await ada.json('POST', '/support/requests', { topic: 'OTHER', subject: 'Keys', message: 'Where are they?', requestKey: 'keys' })).body;
  expect((await fran.json('POST', `/support/requests/${asked.id}/messages`, { message: 'At the desk.' })).status).toBe(200);
  await signIn('ada', `#/help?id=${asked.id}`);
  const [question, answer] = [page.getByTestId('support-message').first(), page.getByTestId('support-message').last()];
  await expect(answer).toContainText('Facility team');
  await expect(answer).toHaveClass('from-team');
  await expect(question).not.toContainText('Facility team');
  await expect(question).not.toHaveClass('from-team');
});

test('AGENT-02: an agent that asks for equipment gets only the rooms that have it', async ({ signIn, agent, as }) => {
  await signIn('ada');
  const { body } = await (await as('ada')).json('GET', '/rooms?equipment=video');
  const wanted = (body.rooms as { id: string }[]).map((r) => r.id).sort();
  await expect.poll(() => agent.names()).toContain('search_rooms');
  const { data } = await agent.call('search_rooms', { date: TODAY, start: '09:00', end: '10:00', equipment: ['video'] });
  const got = data.rooms as { id: string; equipment: string[] }[];
  expect(got.map((r) => r.id).sort()).toEqual(wanted);
  expect(got.length).toBeGreaterThan(0);
  expect(got.filter((r) => !r.equipment.includes('video'))).toEqual([]);
});

test('CONF-02, NFR-08: name and address of a building are announced as required, and without one nothing changes', async ({ page, signIn, as }) => {
  await signIn('fran', '#/admin?section=settings');
  for (const field of ['building-name', 'building-address']) {
    await page.locator('[data-building-id="B-HQ"]').getByTestId('edit-building').click();
    await expect(page.getByTestId(field)).toHaveAttribute('aria-required', 'true');
    await page.getByTestId(field).fill('');
    await page.getByTestId('building-dialog-submit').click();
    await expect(page.getByRole('dialog').getByRole('alert')).not.toBeEmpty();
    await page.getByTestId('building-dialog-close').click();
  }
  const { name, address } = (await (await as('fran')).json('GET', '/buildings/B-HQ')).body;
  expect(name).toBe('Harbour HQ');
  expect(address).toMatch(/\S/);
});

test('VIEW-15: a pasted date without slashes gets them in the right places', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('search-date').fill('05012027');
  await expect(page.getByTestId('search-date')).toHaveValue('05/01/2027');
});

test('BR-16: a colleague added a moment ago can be invited without reloading the page', async ({ page, signIn }) => {
  await signIn('fran', '#/admin?section=users');
  await page.getByTestId('new-user').click();
  await page.getByTestId('user-username').fill('dee');
  await page.getByTestId('user-name').fill('Dee Novak');
  await page.getByTestId('user-password').fill('dee-long-demo-pass');
  await page.getByTestId('user-dialog-submit').click();
  await expect(page.getByTestId('user-row').filter({ hasText: 'Dee Novak' })).toBeVisible();
  await settled(page);
  await page.getByTestId('nav-find').click();
  await search(page);
  await room(page, 'R-CEDAR').getByTestId('book-room').click();
  await expect(page.getByRole('group', { name: 'Invite colleagues' }).getByRole('checkbox', { name: 'Dee Novak' })).toBeVisible();
});
