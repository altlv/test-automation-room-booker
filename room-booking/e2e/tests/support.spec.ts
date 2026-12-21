import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, settled, test, type ApiUser } from '../support/fixtures.ts';

// SUP-01..09 through the browser: what a person does on the page, what the server stored (read back with a separate
// API client), and what the other side sees, all have to agree.
const WCAG = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
type Request = { id: string; status: string; subject: string; topic: string; roomId: string | null; bookingId: string | null;
  messages: { body: string; fromAdmin: boolean; authorId: string }[]; resolution: string | null };

async function inbox(fran: ApiUser, query = 'includeClosed=true') {
  const { status, body } = await fran.json('GET', `/support/inbox?${query}`);
  expect(status).toBe(200);
  return body.requests as Request[];
}
async function request(user: ApiUser, id: string) {
  const { status, body } = await user.json('GET', `/support/requests/${id}`);
  expect(status, JSON.stringify(body)).toBe(200);
  return body as Request;
}
async function ask(user: ApiUser, subject: string, extra: Record<string, unknown> = {}) {
  const { status, body } = await user.json('POST', '/support/requests', {
    topic: 'ROOM', roomId: 'R-CEDAR', subject, message: `${subject}: details`, requestKey: `seed-${subject}`, ...extra });
  expect(status, JSON.stringify(body)).toBe(201);
  return body as Request;
}
async function writeRequest(page: Page, subject: string, message: string, room = 'R-CEDAR') {
  await page.getByTestId('support-new-button').click();
  const dialog = page.getByRole('dialog');
  await dialog.getByTestId('support-room').selectOption(room);
  await dialog.getByTestId('support-subject').fill(subject);
  await dialog.getByTestId('support-message').fill(message);
  await dialog.getByTestId('support-new-submit').click();
  await expect(dialog).toBeHidden();
}
const thread = (page: Page) => page.getByTestId('support-thread');

test.describe('Help and support: the person who writes', () => {
  test('a request written on the page is stored exactly, listed as waiting, and reaches the facility team', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('ada', '#/help');
    await expect(page.getByTestId('support-empty')).toBeVisible();
    await writeRequest(page, 'Projector flickers', 'The projector in Cedar flickers.\nIt started this morning.');
    await expect(thread(page).getByRole('heading')).toHaveText('Projector flickers');
    await expect(page.getByTestId('support-row')).toHaveCount(1);
    await expect(page.getByTestId('support-row').getByTestId('support-status')).toHaveText('Waiting for the team');

    const [stored] = await inbox(fran);
    expect(stored).toMatchObject({ status: 'open', subject: 'Projector flickers', topic: 'ROOM', roomId: 'R-CEDAR' });
    expect((await request(fran, stored.id)).messages.map((m) => m.body)).toEqual(['The projector in Cedar flickers.\nIt started this morning.']);
    const notes = (await fran.json('GET', '/me/notifications')).body.notifications;
    expect(notes.map((n: { subject: string; supportRequestId: string }) => [n.subject, n.supportRequestId]))
      .toEqual([['Support request: Projector flickers', stored.id]]);
  });

  test('markup and line breaks are shown as text, never as HTML (SUP-09)', async ({ page, signIn }) => {
    await signIn('ada', '#/help');
    await writeRequest(page, '<b>bold</b> subject', '<img src=x onerror="window.__pwned=1">\nsecond line');
    const body = thread(page).getByTestId('support-message').first().locator('.message-body');
    await expect(body).toHaveText('<img src=x onerror="window.__pwned=1">\nsecond line', { useInnerText: true });
    await expect(thread(page).locator('img, b')).toHaveCount(0);
    await settled(page);
    // Absence check: wait until the page has settled, then read once (retrying an absence passes at once).
    // eslint-disable-next-line no-restricted-syntax
    expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBeUndefined();
    await expect(thread(page).getByRole('heading')).toHaveText('<b>bold</b> subject');
  });

  test('if the answer to Send is lost on the network, sending again makes no second request', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('ada', '#/help');
    let lost = false;
    await page.route('**/api/v1/support/requests', async (route) => {
      if (route.request().method() === 'POST' && !lost) { lost = true; await route.fetch(); await route.abort('failed'); return; }
      await route.continue();
    });
    await page.getByTestId('support-new-button').click();
    const dialog = page.getByRole('dialog');
    await dialog.getByTestId('support-subject').fill('Flaky wifi');
    await dialog.getByTestId('support-message').fill('Sent on a bad connection');
    await dialog.getByTestId('support-new-submit').click();
    await expect(dialog.getByTestId('support-new-error')).not.toBeEmpty();     // the page saw a failure...
    expect((await inbox(fran)).filter((r) => r.subject === 'Flaky wifi')).toHaveLength(1);   // ...but the server has it
    await dialog.getByTestId('support-new-submit').click();                    // the person tries again
    await expect(dialog).toBeHidden();
    expect((await inbox(fran)).filter((r) => r.subject === 'Flaky wifi')).toHaveLength(1);
  });

  test('sending twice from one dialog makes one request (the dialog keeps its requestKey)', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('ada', '#/help');
    await page.getByTestId('support-new-button').click();
    const dialog = page.getByRole('dialog');
    await dialog.getByTestId('support-subject').fill('Twice');
    await dialog.getByTestId('support-message').fill('Sent twice');
    // Two submits as fast as the page allows; the second is a replay of the first, not a second request.
    await dialog.locator('form').evaluate((form: HTMLFormElement) => { form.requestSubmit(); form.requestSubmit(); });
    await expect(dialog).toBeHidden();
    expect((await inbox(fran)).filter((r) => r.subject === 'Twice')).toHaveLength(1);
  });

  test('a follow-up on an answered request sends it back to the team; a closed one takes no more messages', async ({ page, signIn, as }) => {
    const [ada, fran] = [await as('ada'), await as('fran')];
    const asked = await ask(ada, 'Wifi in Atlas');
    expect((await fran.json('POST', `/support/requests/${asked.id}/messages`, { message: 'Does it work now?' })).status).toBe(200);
    await signIn('ada', `#/help?id=${asked.id}`);
    await expect(thread(page).getByTestId('support-status')).toHaveText('Answered');
    await expect(thread(page).getByTestId('support-message')).toHaveCount(2);
    await thread(page).getByTestId('support-reply').fill('No, still down.');
    await thread(page).getByTestId('support-send').click();
    await expect(thread(page).getByTestId('support-message')).toHaveCount(3);
    await expect(thread(page).getByTestId('support-status')).toHaveText('Waiting for the team');
    expect((await request(fran, asked.id)).status).toBe('open');

    await thread(page).getByTestId('support-close').click();
    await page.getByTestId('support-close-confirm-submit').click();
    await expect(thread(page).getByTestId('support-closed-note')).toBeVisible();
    await expect(thread(page).getByTestId('support-reply')).toHaveCount(0);
    const closed = await request(fran, asked.id);
    expect([closed.status, closed.messages.length]).toEqual(['closed', 3]);
  });

  test('"Report a problem" on My bookings sends a request about that booking', async ({ page, signIn, as }) => {
    const [ada, fran] = [await as('ada'), await as('fran')];
    const booked = await ada.book({ start: '11:00', end: '12:00', title: 'Planning' });
    await signIn('ada', '#/bookings');
    await page.getByTestId('booking-row').filter({ hasText: 'Planning' }).getByTestId('report-problem').click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByTestId('support-topic')).toHaveValue('BOOKING');
    await dialog.getByTestId('support-subject').fill('Room was locked');
    await dialog.getByTestId('support-message').fill('Cedar was locked at 11:00.');
    await dialog.getByTestId('support-new-submit').click();
    await expect(thread(page)).toBeVisible();
    const [stored] = await inbox(fran);
    expect([stored.topic, stored.bookingId, stored.roomId]).toEqual(['BOOKING', booked.id, null]);
  });

  test("someone else's request cannot be opened, and only facility admins have the inbox (SUP-02, SUP-05)", async ({ page, signIn, as }) => {
    const asked = await ask(await as('ada'), 'Private matter');
    await signIn('bo', `#/help?id=${asked.id}`);
    await expect(page.locator('#sp-error')).toHaveText('Support request not found');
    await expect(thread(page)).toHaveCount(0);
    await expect(page.getByTestId('nav-support')).toHaveCount(0);
    await page.goto('/#/support');
    await expect(page).toHaveTitle(/Find a room/);                         // a typed route the role may not open falls back
    await page.goto('about:blank');
    await signIn('aud', '#/support');
    await expect(page.getByTestId('current-user')).toContainText('Auditor');
    await expect(page).toHaveTitle(/Find a room/);
    await expect(page.getByTestId('nav-support')).toHaveCount(0);
    await expect(page.getByTestId('nav-help')).toBeVisible();
  });
});

test.describe('Support inbox: facility admins', () => {
  test('markup a person wrote reaches the admin as text, not as HTML (SUP-09)', async ({ page, signIn, as }) => {
    const asked = await ask(await as('ada'), 'Markup', { message: '<img src=x onerror="window.__pwned=1"><b>loud</b>' });
    await signIn('fran', `#/support?id=${asked.id}`);
    await expect(thread(page).locator('.message-body').first()).toHaveText('<img src=x onerror="window.__pwned=1"><b>loud</b>');
    await expect(thread(page).locator('img, b')).toHaveCount(0);
    await settled(page);
    // Absence check: wait until the page has settled, then read once (retrying an absence passes at once).
    // eslint-disable-next-line no-restricted-syntax
    expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBeUndefined();
  });

  test('waiting requests are listed oldest first; closed ones are hidden, counted, and shown on request', async ({ page, signIn, as }) => {
    const [ada, bo, fran] = [await as('ada'), await as('bo'), await as('fran')];
    const first = await ask(ada, 'First');
    await fran.json('POST', '/test/clock', { advanceMinutes: 5 });
    const second = await ask(bo, 'Second', { topic: 'ACCOUNT', roomId: undefined });
    await fran.json('POST', '/test/clock', { advanceMinutes: 5 });
    const done = await ask(bo, 'Done already');
    expect((await fran.json('POST', `/support/requests/${done.id}/close`, {})).status).toBe(200);

    await signIn('fran', '#/support');
    const ids = () => page.getByTestId('support-row').evaluateAll((rows) => rows.map((r) => (r as HTMLElement).dataset.requestId));
    await expect(page.getByTestId('support-row')).toHaveCount(2);
    await expect.poll(ids).toEqual([first.id, second.id]);
    await expect(page.getByTestId('support-hidden-count')).toHaveText('Closed requests hidden: 1.');
    await page.getByTestId('support-show-closed').check();
    await expect(page.getByTestId('support-row')).toHaveCount(3);
    await expect.poll(ids).toEqual([first.id, second.id, done.id]);
    await page.getByTestId('support-filter-topic').selectOption('ACCOUNT');
    await expect(page.getByTestId('support-row')).toHaveCount(1);
    await expect(page.getByTestId('support-from')).toHaveText('Bo Marsh');
  });

  test('a reply and a close from the inbox reach the requester: status, message, resolution and a notification link', async ({ page, signIn, as, browser, app }) => {
    const ada = await as('ada');
    const asked = await ask(ada, 'Ember projector');
    await signIn('fran', `#/support?id=${asked.id}`);
    await thread(page).getByTestId('support-reply').fill('A technician comes at 11:00.');
    await thread(page).getByTestId('support-send').click();
    await expect(thread(page).getByTestId('support-status')).toHaveText('Answered');
    await thread(page).getByTestId('support-close').click();
    await page.getByTestId('support-resolution-input').fill('Lamp replaced.');
    await page.getByTestId('support-close-dialog-submit').click();
    await expect(thread(page).getByTestId('support-resolution')).toHaveText('Lamp replaced.');
    await expect(page.getByTestId('support-row')).toHaveCount(0);           // closed: gone from the default view

    const stored = await request(ada, asked.id);
    expect(stored).toMatchObject({ status: 'closed', resolution: 'Lamp replaced.' });
    expect(stored.messages.map((m) => [m.fromAdmin, m.body])).toEqual([[false, 'Ember projector: details'], [true, 'A technician comes at 11:00.']]);
    // Closed means closed for the requester too, whatever their page shows (SUP-03).
    const late = await ada.json('POST', `/support/requests/${asked.id}/messages`, { message: 'One more thing' });
    expect([late.status, late.body.error.code]).toEqual([409, 'SUPPORT_REQUEST_CLOSED']);
    expect((await request(ada, asked.id)).messages).toHaveLength(2);

    // The requester, in their own browser, follows the notification link to the closed conversation.
    const other = await browser.newContext({ baseURL: app.baseURL });
    const adaPage = await other.newPage();
    expect((await adaPage.request.post('/api/v1/test/session', { data: { username: 'ada' } })).status()).toBe(200);
    await adaPage.goto('/#/notifications');
    const note = adaPage.getByTestId('notification').filter({ hasText: 'Reply: Ember projector' });
    await note.getByTestId('notification-link').click();
    await expect(adaPage).toHaveURL(new RegExp(`#/help\\?id=${asked.id}$`));
    await expect(adaPage.getByTestId('support-thread').getByTestId('support-resolution')).toHaveText('Lamp replaced.');
    await other.close();
  });

  test('the help page and the inbox with a conversation open have no automated WCAG A/AA violations', async ({ page, signIn, as }) => {
    const asked = await ask(await as('ada'), 'Accessible?');
    for (const [user, hash] of [['ada', `#/help?id=${asked.id}`], ['fran', `#/support?id=${asked.id}`]] as const) {
      await page.goto('about:blank');                                        // a hash change alone would keep the old user
      await signIn(user, hash);
      await expect(thread(page)).toBeVisible();
      const { violations } = await new AxeBuilder({ page: page as never }).withTags(WCAG).analyze();
      expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`), `${user} ${hash}`).toEqual([]);
    }
  });
});

test.describe('SUP-10: someone else answers while you are writing', () => {
  test('Fran\'s reply from a stale view is not sent; she sees Bo\'s new message, keeps her text, and can send it', async ({ page, signIn, as }) => {
    const bo = await as('bo');
    const asked = await ask(bo, 'Stale view');
    await signIn('fran', `#/support?id=${asked.id}`);
    await expect(thread(page).getByTestId('support-message')).toHaveCount(1);
    await page.getByTestId('support-reply').fill('Is the projector on the right input?');
    // Meanwhile Bo adds a message from his own browser.
    expect((await bo.json('POST', `/support/requests/${asked.id}/messages`, { message: 'Fixed itself after a restart.' })).status).toBe(200);
    await page.getByTestId('support-send').click();
    await expect(page.getByTestId('support-changed')).toBeVisible();
    await expect(thread(page).getByTestId('support-message')).toHaveCount(2);
    await expect(thread(page).getByTestId('support-message').last()).toContainText('Fixed itself after a restart.');
    await expect(page.getByTestId('support-reply')).toHaveValue('Is the projector on the right input?');
    const stored = await (await as('fran')).json('GET', `/support/requests/${asked.id}`);
    expect((stored.body as Request).messages.map((m) => m.body)).toEqual(['Stale view: details', 'Fixed itself after a restart.']);
    await page.getByTestId('support-reply').fill('Good to hear. Closing this one.');
    await page.getByTestId('support-send').click();
    await expect(thread(page).getByTestId('support-message')).toHaveCount(3);
    await expect(page.getByTestId('support-changed')).toHaveCount(0);
  });
});
