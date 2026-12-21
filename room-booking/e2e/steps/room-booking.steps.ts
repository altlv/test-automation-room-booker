/**
 * Step definitions for the room booking features. They reuse the e2e fixtures: `app` (its own server, DATA_DIR and
 * frozen clock per scenario), `as` (API clients as seeded users), `signIn`, `page` and `agent` (the WebMCP host
 * stand-in). People and rooms are named as the business names them; the steps resolve them to IDs.
 * Every Then reads state back from the server or the page; none trusts the answer of the step it checks.
 */
import { createBdd, test as bddBase } from 'playwright-bdd';
import { mergeTests } from '@playwright/test';
import { expect, test as base, TODAY, type ApiUser, type Booking, type ToolResult, type Username } from '../support/fixtures.ts';

type Answer = { status: number; body: any };
interface World {
  bookings: Record<string, Booking>;
  last?: Answer;
  first?: Answer;
  lastRequest?: Record<string, unknown>;
  found?: any[];
  lookups?: number;
  toolCall?: Promise<ToolResult>;
  toolResult?: ToolResult;
  closure?: Answer;
  support: Record<string, { id: string }>;
}

export const test = mergeTests(bddBase, base).extend<{ world: World }>({
  world: async ({}, use) => use({ bookings: {}, support: {} }),
});
const { Given, When, Then } = createBdd(test);

const PEOPLE: Record<string, Username> = { Ada: 'ada', Bo: 'bo', Cy: 'cy', Fran: 'fran', Aud: 'aud' };
const ROOMS: Record<string, string> = { Atlas: 'R-ATLAS', Boreal: 'R-BOREAL', Cedar: 'R-CEDAR', Dune: 'R-DUNE', Ember: 'R-EMBER',
  Fjord: 'R-FJORD', 'Aurora boardroom': 'R-AURORA', Mill: 'R-MILL', Kiln: 'R-KILN' };
const person = (name: string) => { const u = PEOPLE[name]; if (!u) throw new Error(`Unknown person ${name}`); return u; };
const room = (name: string) => { const id = ROOMS[name]; if (!id) throw new Error(`Unknown room ${name}`); return id; };
const ALL = 'pending,active,checked_in,cancelled,released,rejected';
const booking = (world: World, title: string) => { const b = world.bookings[title]; if (!b) throw new Error(`No booking "${title}" in this scenario`); return b; };

async function book(user: ApiUser, world: World, roomName: string, date: string, start: string, end: string, people: number, title: string, key?: string) {
  world.lastRequest = { roomId: room(roomName), date, start, end, attendeeCount: people, title, attendees: [], private: false,
    requestKey: key ?? `bdd-${user.username}-${roomName}-${date}-${start}-${end}-${title}` };
  world.last = await user.json('POST', '/bookings', world.lastRequest);
  if (world.last.status < 300) world.bookings[title] = world.last.body;
  return world.last;
}

// ---------- time ----------
Given('it is Monday 4 January 2027, 08:00 at Harbour HQ', async ({ as }) => {
  const clock = (await (await as('fran')).json('GET', '/test/clock')).body;
  // The clock reports UTC; Harbour HQ is in Europe/Berlin (UTC+1 in January), so 08:00 there is 07:00 UTC.
  expect(clock.now).toBe('2027-01-04T07:00+00:00');
  expect(clock.frozen).toBe(true);
});

Given('it is now {word}', async ({ as }, time: string) => {
  const set = await (await as('fran')).json('POST', '/test/clock', { now: `${TODAY}T${time}` });
  expect(set.status, JSON.stringify(set.body)).toBe(200);
  const [h, m] = time.split(':').map(Number);
  expect(set.body.now, 'local Harbour HQ time, reported in UTC').toBe(`${TODAY}T${String(h - 1).padStart(2, '0')}:${String(m).padStart(2, '0')}+00:00`);
});

// ---------- booking ----------
When('{word} books {string} today from {word} to {word} for {int} people as {string}', async ({ as, world }, who: string, r: string, s: string, e: string, n: number, title: string) => {
  await book(await as(person(who)), world, r, TODAY, s, e, n, title);
});
When('{word} books {string} today from {word} to {word} for {int} person as {string} with request key {string}', async ({ as, world }, who: string, r: string, s: string, e: string, n: number, title: string, key: string) => {
  world.first = await book(await as(person(who)), world, r, TODAY, s, e, n, title, key);
});
When('{word} books {string} on {word} from {word} to {word} for {int} people as {string}', async ({ as, world }, who: string, r: string, d: string, s: string, e: string, n: number, title: string) => {
  await book(await as(person(who)), world, r, d, s, e, n, title);
});
When('{word} sends the same request again with request key {string}', async ({ as, world }, who: string, key: string) => {
  expect(world.lastRequest?.requestKey).toBe(key);
  world.last = await (await as(person(who))).json('POST', '/bookings', world.lastRequest);
});
Given('{word} has booked {string} today from {word} to {word}', async ({ as, world }, who: string, r: string, s: string, e: string) => {
  expect((await book(await as(person(who)), world, r, TODAY, s, e, 1, `${who}'s ${r} meeting`)).status).toBe(201);
});
Given('{word} has booked {string} today from {word} to {word} as {string}', async ({ as, world }, who: string, r: string, s: string, e: string, title: string) => {
  expect((await book(await as(person(who)), world, r, TODAY, s, e, 1, title)).status).toBe(201);
});

Then('the booking is confirmed', async ({ as, world }) => {
  expect(world.last!.status, JSON.stringify(world.last!.body)).toBe(201);
  expect((await (await as('fran')).get(world.last!.body.id)).status).toBe('active');
});
Then('the booking is waiting for approval', async ({ as, world }) => {
  expect(world.last!.status, JSON.stringify(world.last!.body)).toBe(201);
  expect((await (await as('fran')).get(world.last!.body.id)).status).toBe('pending');
});
Then('the booking is refused because the room is already booked', ({ world }) => {
  expect([world.last!.status, world.last!.body.error?.code]).toEqual([409, 'BOOKING_CONFLICT']);
});
Then('the booking is refused because the room is too small', ({ world }) => {
  expect(world.last!.body.error?.code).toBe('CAPACITY_EXCEEDED');
});
Then('the booking is refused with reason {string}', ({ world }, code: string) => {
  expect(world.last!.status).toBeGreaterThanOrEqual(400);
  expect(world.last!.body.error?.code).toBe(code);
});
Then('both answers are the same booking', ({ world }) => {
  expect([world.first!.status, world.last!.status]).toEqual([201, 200]);
  expect(world.last!.body.id).toBe(world.first!.body.id);
});
Then('{word} has no bookings', async ({ as }, who: string) => {
  expect(await (await as(person(who))).list({ mine: 'true', from: TODAY, status: ALL })).toEqual([]);
});
Then('{word} has {int} booking(s)', async ({ as }, who: string, n: number) => {
  expect(await (await as(person(who))).list({ mine: 'true', from: TODAY, status: ALL })).toHaveLength(n);
});
Then('{string} has {int} bookings today', async ({ as }, r: string, n: number) => {
  expect(await (await as('fran')).list({ from: TODAY, to: TODAY, roomId: room(r) })).toHaveLength(n);
});
Then('{word}\'s bookings show {string} in {string} from {word} to {word}', async ({ page, signIn }, who: string, title: string, r: string, s: string, e: string) => {
  await signIn(person(who), '#/bookings');
  const row = page.getByTestId('booking-list').getByTestId('booking-row').filter({ hasText: title });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText(r);
  await expect(row).toContainText(`${s}`);
  await expect(row).toContainText(`${e}`);
});
// Used after the agent acted in the signed-in page: open that same person's My bookings page.
Then('{word}\'s bookings show {string}', async ({ page }, who: string, title: string) => {
  await page.goto('/#/bookings');
  await expect(page.getByTestId('current-user')).toContainText(who);
  await expect(page.getByTestId('booking-list').getByTestId('booking-row').filter({ hasText: title })).toHaveCount(1);
});

// ---------- status of a named booking ----------
for (const [phrase, status] of [['is active', 'active'], ['is still active', 'active'], ['is checked in', 'checked_in'], ['is cancelled', 'cancelled']] as const) {
  Then(`{string} ${phrase}`, async ({ as, world }, title: string) => {
    expect((await (await as('fran')).get(booking(world, title).id)).status).toBe(status);
  });
}
Then('{string} is released because nobody showed up', async ({ as, world }, title: string) => {
  expect(await (await as('fran')).get(booking(world, title).id)).toMatchObject({ status: 'released', cancelReason: 'NO_SHOW' });
});
Then('{string} is cancelled because of the closure', async ({ as, world }, title: string) => {
  expect(await (await as('fran')).get(booking(world, title).id)).toMatchObject({ status: 'cancelled', cancelReason: 'CLOSURE' });
});
Then('{string} is rejected with the reason {string}', async ({ as, world }, title: string, reason: string) => {
  const stored = await (await as('fran')).get(booking(world, title).id);
  expect(stored.status).toBe('rejected');
  expect(JSON.stringify(stored)).toContain(reason);
});
Then('{string} is free again today from {word} to {word}', async ({ as }, r: string, s: string, e: string) => {
  const rooms = (await (await as('ada')).json('GET', `/rooms?${new URLSearchParams({ date: TODAY, start: s, end: e })}`)).body.rooms;
  expect(rooms.find((x: { id: string }) => x.id === room(r))?.available).toBe(true);
});

// ---------- check-in ----------
When('the reminders are sent', async ({ as }) => {
  expect((await (await as('fran')).json('POST', '/test/jobs/send-reminders/run')).status).toBe(200);
});
async function reminder(as: (u: Username) => Promise<ApiUser>, world: World, who: string, title: string) {
  const { body } = await (await as(person(who))).json('GET', '/me/notifications');
  const found = body.notifications.filter((n: { type: string; bookingId: string }) => n.type === 'BOOKING_REMINDER' && n.bookingId === booking(world, title).id);
  expect(found, `${who} has exactly one reminder for "${title}"`).toHaveLength(1);
  return found[0] as { body: string; subject: string };
}
Then('{word} is reminded that {string} starts at {word} and check-in opens at {word}', async ({ as, world }, who: string, title: string, start: string, opens: string) => {
  const note = await reminder(as, world, who, title);
  expect(note.subject).toBe(`Starting soon: ${title}`);
  expect(note.body).toContain(`starts at ${start}. Check-in opens at ${opens} in My bookings.`);
});
Then('the reminder holds no link to copy by hand', async ({ as, world }) => {
  const note = await reminder(as, world, 'Ada', Object.keys(world.bookings)[0]);
  expect(note.body).not.toContain('/#');
  expect(note.body).not.toContain(Object.values(world.bookings)[0].id);
});

When('{word} checks in to {string}', async ({ as, world }, who: string, title: string) => {
  world.last = await (await as(person(who))).json('POST', `/bookings/${booking(world, title).id}/check-in`);
});
Then('the check-in is refused', ({ world }) => {
  expect(world.last!.status, JSON.stringify(world.last!.body)).toBeGreaterThanOrEqual(400);
});
When(/^the release of no-shows (?:runs|has run)$/, async ({ as }) => {
  expect((await (await as('fran')).json('POST', '/test/jobs/release-no-shows/run')).status).toBe(200);
});

// ---------- facilitators' view ----------
When('Fran opens All bookings', async ({ signIn, page }) => {
  await signIn('fran', `#/all?from=${TODAY}`);
  await expect(page.getByTestId('all-total')).not.toBeEmpty();
});
Then('Fran does not see {string} and is told {int} removed booking is hidden', async ({ page }, title: string, n: number) => {
  const list = page.getByTestId('all-booking-list');
  await expect(list.getByTestId('booking-row').filter({ hasText: title })).toHaveCount(0);
  await expect(page.getByTestId('all-hidden-removed')).toContainText(`${n} removed booking`);
});
When('Fran shows removed bookings', async ({ page }) => {
  await page.getByTestId('all-show-removed').check();
});
Then('Fran sees {string} as released', async ({ page }) => {
  const row = page.getByTestId('all-booking-list').getByTestId('booking-row').filter({ hasText: 'Planning' });
  await expect(row).toHaveCount(1);
  await expect(row.getByTestId('status')).toHaveText(/released/i);
});

// ---------- approval ----------
When('Fran approves {string}', async ({ as, world }, title: string) => {
  world.last = await (await as('fran')).json('POST', `/bookings/${booking(world, title).id}/approve`);
  expect(world.last.status, JSON.stringify(world.last.body)).toBe(200);
});
When('Fran rejects {string} because {string}', async ({ as, world }, title: string, reason: string) => {
  world.last = await (await as('fran')).json('POST', `/bookings/${booking(world, title).id}/reject`, { reason });
  expect(world.last.status, JSON.stringify(world.last.body)).toBe(200);
});
for (const [outcome, type] of [['approved', 'BOOKING_APPROVED'], ['rejected', 'BOOKING_REJECTED'], ['cancelled', 'BOOKING_CANCELLED']] as const) {
  Then(`{word} is told the booking was ${outcome}`, async ({ as }, who: string) => {
    const { body } = await (await as('fran')).json('GET', `/test/outbox?${new URLSearchParams({ recipient: person(who), type })}`);
    expect(body.notifications, `${who} should have a ${type} notification`).toHaveLength(1);
  });
}

// ---------- closures ----------
async function close(as: (u: Username) => Promise<ApiUser>, world: World, name: string, confirm: boolean) {
  world.closure = await (await as('fran')).json('POST', `/buildings/B-HQ/closures${confirm ? '?confirm=true' : ''}`, { name, date: TODAY, start: '09:00', end: '10:00' });
}
When('Fran closes Harbour HQ today from 09:00 to 10:00 for {string}', async ({ as, world }, name: string) => { await close(as, world, name, false); });
When('Fran closes Harbour HQ today from 09:00 to 10:00 for {string} and confirms', async ({ as, world }, name: string) => {
  await close(as, world, name, true);
  expect(world.closure!.status, JSON.stringify(world.closure!.body)).toBe(201);
});
Then('the closure is held back because {int} booking is affected', ({ world }, n: number) => {
  expect([world.closure!.status, world.closure!.body.error?.code]).toEqual([409, 'CLOSURE_AFFECTS_BOOKINGS']);
  expect(world.closure!.body.error.details).toHaveLength(n);
});
Then('nobody can book {string} today from 09:00 to 10:00', async ({ as, world }, r: string) => {
  await book(await as('ada'), world, r, TODAY, '09:00', '10:00', 1, 'During the closure');
  expect(world.last!.body.error?.code).toBe('BUILDING_CLOSED');
});

// ---------- the agent ----------
Given('Ada is signed in with an agent in her browser', async ({ signIn, agent }) => {
  await signIn('ada');
  await expect.poll(() => agent.names()).toContain('book_room');
});
When('the agent looks for a room for {int} people today from {word} to {word}', async ({ agent, world }, n: number, s: string, e: string) => {
  const result = await agent.call('search_rooms', { date: TODAY, start: s, end: e, minCapacity: n });
  expect(result.isError).toBe(false);
  world.found = result.data.rooms.filter((r: { available: boolean }) => r.available);
  expect(world.found!.length).toBeGreaterThan(0);
});
When('the agent books the first free room it found as {string}', async ({ agent, world }, title: string) => {
  const choice = world.found![0];
  world.toolResult = await agent.call('book_room', { roomId: choice.id, date: TODAY, start: '09:00', end: '10:00', title, attendeeCount: 6 });
  expect(world.toolResult.isError, JSON.stringify(world.toolResult.data)).toBe(false);
});
When('the agent books {string} today from {word} to {word} for {int} people as {string}', async ({ agent, world }, r: string, s: string, e: string, n: number, title: string) => {
  world.toolResult = await agent.call('book_room', { roomId: room(r), date: TODAY, start: s, end: e, title, attendeeCount: n });
});
Then('the agent is told the room is restricted', ({ world }) => {
  expect([world.toolResult!.isError, world.toolResult!.data.error?.code]).toEqual([true, 'ROOM_RESTRICTED']);
});
When('the agent asks to cancel {string}', async ({ agent, page, world }, title: string) => {
  await page.reload();
  await expect.poll(() => agent.names()).toContain('cancel_booking');
  world.toolCall = agent.call('cancel_booking', { bookingId: booking(world, title).id });
  await expect(page.getByTestId('agent-confirm-intro')).toContainText(title);
});
When('Ada declines', async ({ page, world }) => {
  await page.getByTestId('agent-confirm-close').click();
  world.toolResult = await world.toolCall;
});
When('Ada agrees', async ({ page, world }) => {
  await page.getByTestId('agent-confirm-submit').click();
  world.toolResult = await world.toolCall;
  expect(world.toolResult!.data.cancelled).toBe(true);
});
Then('the agent is told Ada declined', ({ world }) => {
  expect(world.toolResult!.data).toEqual({ cancelled: false, reason: 'The user declined.' });
});

// ---------- floor view ----------
const tile = (page: import('@playwright/test').Page, r: string) => page.locator(`[data-testid="floor-room"][data-room-id="${room(r)}"]`);
When('Ada opens the floor view for Harbour HQ today from {word} to {word}', async ({ signIn }, s: string, e: string) => {
  await signIn('ada', `#/floors?${new URLSearchParams({ buildingId: 'B-HQ', date: TODAY, start: s, end: e })}`);
});
Then('Ada sees {int} floors', async ({ page }, n: number) => {
  await expect(page.getByTestId('floor')).toHaveCount(n);
});
Then('{string} is shown as booked and {string} as free', async ({ page }, busy: string, free: string) => {
  await expect(tile(page, busy)).toHaveAttribute('data-status', 'busy');
  await expect(tile(page, free)).toHaveAttribute('data-status', 'free');
});
When('Ada books {string} from the floor plan as {string}', async ({ page }, r: string, title: string) => {
  await tile(page, r).click();
  await page.getByTestId('book-meeting-title').fill(title);
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.getByRole('dialog')).toBeHidden();
});
Then('{string} is shown as booked', async ({ page }, r: string) => {
  await expect(tile(page, r)).toHaveAttribute('data-status', 'busy');
});

// ---------- help and support (SUP) ----------
const supportRequest = (world: World, subject: string) => {
  const r = world.support[subject]; if (!r) throw new Error(`No support request "${subject}" in this scenario`); return r;
};
async function allRequests(as: (u: Username) => Promise<ApiUser>) {
  const { status, body } = await (await as('fran')).json('GET', '/support/inbox?includeClosed=true&limit=200');
  expect(status).toBe(200);
  return body.requests as { id: string; subject: string; status: string }[];
}
async function askTeam(user: ApiUser, world: World, subject: string, extra: Record<string, unknown> = {}) {
  world.lastRequest = { topic: 'ROOM', roomId: 'R-CEDAR', subject, message: `About ${subject}.`, requestKey: `bdd-support-${user.username}-${subject}`, ...extra };
  world.last = await user.json('POST', '/support/requests', world.lastRequest);
  if (world.last.status < 300) world.support[subject] = world.last.body;
  return world.last;
}

When('{word} writes to the facility team about {string}: {string}', async ({ page, signIn, as, world }, who: string, roomName: string, subject: string) => {
  await signIn(person(who), '#/help');
  await page.getByTestId('support-new-button').click();
  const dialog = page.getByRole('dialog');
  await dialog.getByTestId('support-room').selectOption(room(roomName));
  await dialog.getByTestId('support-subject').fill(subject);
  await dialog.getByTestId('support-message').fill(`${subject}, since this morning.`);
  await dialog.getByTestId('support-new-submit').click();
  await expect(page.getByTestId('support-thread').getByRole('heading')).toHaveText(subject);
  const stored = (await allRequests(as)).find((r) => r.subject === subject);
  expect(stored, 'the request reached the server').toBeTruthy();
  world.support[subject] = stored!;
});

Given('{word} has asked the facility team about {string}', async ({ as, world }, who: string, subject: string) => {
  expect((await askTeam(await as(person(who)), world, subject)).status).toBe(201);
});

Given('{word} has asked the facility team {int} times since {word}', async ({ as, world }, who: string, n: number, time: string) => {
  const user = await as(person(who));
  const fran = await as('fran');
  const [h, m] = time.split(':').map(Number);
  for (let i = 0; i < n; i += 1) {
    const at = `${TODAY}T${String(h).padStart(2, '0')}:${String(m + i * 10).padStart(2, '0')}`;
    expect((await fran.json('POST', '/test/clock', { now: at })).status).toBe(200);
    expect((await askTeam(user, world, `Question ${i + 1}`)).status).toBe(201);
  }
});

When('{word} sends another support request', async ({ as, world }, who: string) => {
  await askTeam(await as(person(who)), world, 'One more');
});

const PROBLEMS: Record<string, Record<string, unknown>> = {
  'no subject': { subject: '' }, 'a subject of 121 characters': { subject: 'x'.repeat(121) },
  'an empty message': { message: '' }, 'the topic "PRAISE"': { topic: 'PRAISE' },
};
When(/^Ada sends a support request with (.+)$/, async ({ as, world }, problem: string) => {
  const extra = PROBLEMS[problem]; if (!extra) throw new Error(`Unknown problem ${problem}`);
  await askTeam(await as('ada'), world, 'Broken request', extra);
});

Then(/^the request is refused because of the (\w+)$/, ({ world }, field: string) => {
  expect(world.last!.status).toBe(400);
  expect(world.last!.body.error.details[0].field).toBe(field);
});

Then(/^the facility team has (no|\d+) requests?$/, async ({ as }, n: string) => {
  expect(await allRequests(as)).toHaveLength(n === 'no' ? 0 : Number(n));
});

Then('{word} is asked to wait before writing again', ({ world }) => {
  expect(world.last!.status).toBe(429);
  expect(world.last!.body.error.code).toBe('SUPPORT_LIMIT');
});

Then('{word} is told about {string}', async ({ as, world }, who: string, subject: string) => {
  const { body } = await (await as(person(who))).json('GET', '/me/notifications');
  const note = body.notifications.find((n: { subject: string }) => n.subject === `Support request: ${subject}`);
  expect(note, `${who} has a notification about "${subject}"`).toBeTruthy();
  expect(note.supportRequestId).toBe(supportRequest(world, subject).id);
});

Then('Fran sees {string} in the support inbox, waiting for the team', async ({ page, signIn, world }, subject: string) => {
  await page.goto('about:blank');
  await signIn('fran', '#/support');
  const row = page.locator(`[data-testid="support-row"][data-request-id="${supportRequest(world, subject).id}"]`);
  await expect(row.getByTestId('support-status')).toHaveText('Waiting for the team');
});

When('Fran answers {string} with {string}', async ({ page, signIn, world }, subject: string, text: string) => {
  await page.goto('about:blank');
  await signIn('fran', `#/support?id=${supportRequest(world, subject).id}`);
  const thread = page.getByTestId('support-thread');
  await thread.getByTestId('support-reply').fill(text);
  await thread.getByTestId('support-send').click();
  await expect(thread.getByTestId('support-status')).toHaveText('Answered');
});

Then('{word} sees {string} as answered, with the reply {string}', async ({ page, signIn, world }, who: string, subject: string, text: string) => {
  await page.goto('about:blank');
  await signIn(person(who), `#/help?id=${supportRequest(world, subject).id}`);
  const thread = page.getByTestId('support-thread');
  await expect(thread.getByTestId('support-status')).toHaveText('Answered');
  await expect(thread.getByTestId('support-message').last()).toContainText(text);
});

Then('{word} is told the team answered {string}', async ({ as, world }, who: string, subject: string) => {
  const { body } = await (await as(person(who))).json('GET', '/me/notifications');
  const subjects = body.notifications.filter((n: { supportRequestId: string }) => n.supportRequestId === supportRequest(world, subject).id)
    .map((n: { subject: string }) => n.subject);
  expect(subjects).toEqual([`Reply: ${subject}`]);
});

Given('Fran has closed {string} noting {string}', async ({ as, world }, subject: string, note: string) => {
  const { status } = await (await as('fran')).json('POST', `/support/requests/${supportRequest(world, subject).id}/close`, { resolution: note });
  expect(status).toBe(200);
});

When('{word} adds {string} to {string}', async ({ as, world }, who: string, text: string, subject: string) => {
  world.last = await (await as(person(who))).json('POST', `/support/requests/${supportRequest(world, subject).id}/messages`, { message: text });
});

Then('the message is refused because the request is closed', ({ world }) => {
  expect(world.last!.status).toBe(409);
  expect(world.last!.body.error.code).toBe('SUPPORT_REQUEST_CLOSED');
});

Then('{string} still has {int} message(s)', async ({ as, world }, subject: string, n: number) => {
  const { body } = await (await as('fran')).json('GET', `/support/requests/${supportRequest(world, subject).id}`);
  expect(body.messages).toHaveLength(n);
});

When('{word} looks for {string}', async ({ as, world }, who: string, subject: string) => {
  world.last = await (await as(person(who))).json('GET', `/support/requests/${supportRequest(world, subject).id}`);
});

Then('{word} is told there is no such request', ({ world }) => {
  expect(world.last!.status).toBe(404);
  expect(world.last!.body.error.code).toBe('SUPPORT_REQUEST_NOT_FOUND');
});

When('Fran opens the support inbox', async ({ signIn }) => {
  await signIn('fran', '#/support');
});

Then('Fran sees only {string} and is told {int} closed request is hidden', async ({ page }, subject: string, n: number) => {
  await expect(page.getByTestId('support-row')).toHaveCount(1);
  await expect(page.getByTestId('support-row')).toContainText(subject);
  await expect(page.getByTestId('support-hidden-count')).toHaveText(`Closed requests hidden: ${n}.`);
});

When('Fran shows closed requests', async ({ page }) => {
  await page.getByTestId('support-show-closed').check();
});

Then('Fran sees {string} and {string}', async ({ page }, a: string, b: string) => {
  await expect(page.getByTestId('support-row')).toHaveCount(2);
  for (const subject of [a, b]) await expect(page.getByTestId('support-row').filter({ hasText: subject })).toHaveCount(1);
});

// ---------- VIEW-15: dates are written day first ----------
When('{word} opens Find a room', async ({ page, signIn }, who: string) => {
  await signIn(person(who), '#/find');
  await expect(page.getByTestId('book-room').first()).toBeVisible();
});
When('{word} types {string} into the date on Find a room', async ({ page, signIn }, who: string, typed: string) => {
  await signIn(person(who), '#/find');
  await page.getByTestId('search-date').clear();
  await page.getByTestId('search-date').pressSequentially(typed);
});
Then('the date field shows {string}', async ({ page }, shown: string) => {
  await expect(page.getByTestId('search-date')).toHaveValue(shown);
});
When('{word} books the first free room from Find a room on {string} as {string}', async ({ page, signIn }, who: string, day: string, title: string) => {
  await signIn(person(who), '#/find');
  await page.getByTestId('book-room').first().click();
  await page.getByTestId('book-meeting-title').fill(title);
  await page.getByTestId('book-date').fill(day);
  await page.getByTestId('book-dialog-submit').click();
  await expect(page.locator('#dialog')).toBeHidden();
});
Then('{string} is booked for {word}', async ({ as }, title: string, iso: string) => {
  await expect.poll(async () => (await (await as('fran')).list({ from: TODAY })).filter((b) => b.title === title).map((b) => b.date)).toEqual([iso]);
});
When('{word} searches Find a room for {string}', async ({ page, signIn, world }, who: string, typed: string) => {
  await signIn(person(who), '#/find');
  await expect(page.getByTestId('book-room').first()).toBeVisible();          // the first search has run
  world.lookups = 0;
  page.on('request', (r) => { if (r.url().includes('/api/v1/rooms?')) world.lookups = (world.lookups ?? 0) + 1; });
  await page.getByTestId('search-date').fill(typed);
  await page.getByTestId('search-submit').click();
});
Then('{word} is asked to write the date as DD\\/MM\\/YYYY', async ({ page }) => {
  await expect(page.getByTestId('search-error')).toHaveText('Enter the date as DD/MM/YYYY, for example 05/01/2027.');
  await expect(page.getByTestId('search-date')).toBeFocused();
});
Then('no rooms were looked up for it', ({ world }) => {
  expect(world.lookups).toBe(0);
});
