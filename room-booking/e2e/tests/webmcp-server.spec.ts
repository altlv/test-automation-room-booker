import type { Request } from '@playwright/test';
import { expect, settled, test, TODAY } from '../support/fixtures.ts';

// AGENT-02..05, the server side of WebMCP: a tool call is an ordinary API call made as the signed-in user, so every
// server rule must apply to it exactly as to the buttons. Each test checks the tool's result AND the server's stored
// state through a separate API client, and where it matters compares the tool's error with a direct API call.
const slot = { roomId: 'R-CEDAR', date: TODAY, start: '09:00', end: '10:00', title: 'Agent booking', attendeeCount: 3 };

test.describe('WebMCP: server rules behind the tools', { tag: '@webmcp' }, () => {
  test('book_room creates the booking as the signed-in user, over the session with a CSRF token and no API token', async ({ page, signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const sent = page.waitForRequest((r) => r.url().endsWith('/api/v1/bookings') && r.method() === 'POST');
    const result = await agent.call('book_room', slot);
    expect(result.isError, JSON.stringify(result.data)).toBe(false);
    expect(result.data).toMatchObject({ status: 'active', room: 'Cedar', date: TODAY, start: '09:00', end: '10:00', replay: false });
    const headers = await (await sent as Request).allHeaders();
    expect(headers['x-csrf-token']).toBeTruthy();
    expect(headers.cookie).toContain('=');
    expect(headers.authorization).toBeUndefined();
    const stored = await (await as('fran')).get(result.data.id);
    expect(stored).toMatchObject({ organizerId: 'U-ADA', createdBy: 'U-ADA', roomId: 'R-CEDAR', title: 'Agent booking', attendeeCount: 3, status: 'active', version: 1 });
  });

  test('the same requestKey twice is a replay: same booking, replay flag set, one row on the server', async ({ signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const first = await agent.call('book_room', { ...slot, requestKey: 'agent-retry-1' });
    const second = await agent.call('book_room', { ...slot, requestKey: 'agent-retry-1' });
    expect([first.data.replay, second.data.replay]).toEqual([false, true]);
    expect(second.data.id).toBe(first.data.id);
    expect((await (await as('ada')).list({ mine: 'true', from: TODAY })).map((b) => b.id)).toEqual([first.data.id]);
  });

  test('without a requestKey each call is a new request: a second identical call is refused as a conflict, not booked twice', async ({ signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    expect((await agent.call('book_room', slot)).isError).toBe(false);
    const again = await agent.call('book_room', slot);
    expect([again.isError, again.data.error.code]).toEqual([true, 'BOOKING_CONFLICT']);
    expect(await (await as('ada')).list({ mine: 'true', from: TODAY })).toHaveLength(1);
  });

  test('a slot someone else holds is a BOOKING_CONFLICT and the other booking is untouched', async ({ signIn, agent, as }) => {
    const theirs = await (await as('bo')).book({ roomId: 'R-CEDAR', start: '09:30', end: '10:30' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const result = await agent.call('book_room', slot);
    expect([result.isError, result.data.error.code]).toEqual([true, 'BOOKING_CONFLICT']);
    const fran = await as('fran');
    expect((await fran.list({ from: TODAY, roomId: 'R-CEDAR' })).map((b) => b.id)).toEqual([theirs.id]);
  });

  // Arguments that pass the tool's own schema but break a server rule. The tool must surface the server's verdict,
  // with the same error code a direct API call gets, and nothing may be stored.
  const SERVER_RULES: [string, Record<string, unknown>, string][] = [
    ['more people than seats (Atlas has 4)', { roomId: 'R-ATLAS', attendeeCount: 5 }, 'CAPACITY_EXCEEDED'],
    ['a room only assistants and admins may book', { roomId: 'R-AURORA', start: '11:00', end: '12:00', attendeeCount: 4 }, 'ROOM_RESTRICTED'],
    ['after opening hours', { start: '19:30', end: '20:30' }, 'OUTSIDE_OPENING_HOURS'],
    ['a Saturday', { date: '2027-01-09' }, 'WEEKEND_NOT_BOOKABLE'],
    ['a slot that has already started', { start: '07:45', end: '08:30' }, 'BOOKING_IN_PAST'],
    ['times off the 15-minute grid', { start: '09:10', end: '10:00' }, 'VALIDATION_ERROR'],
    ['longer than the room allows (Kiln: 2 hours)', { roomId: 'R-KILN', start: '09:00', end: '11:15' }, 'DURATION_TOO_LONG'],
    ['further ahead than the booking horizon', { date: '2027-06-01' }, 'BEYOND_BOOKING_HORIZON'],
    ['end before start', { start: '10:00', end: '09:00' }, 'VALIDATION_ERROR'],
  ];
  for (const [rule, change, code] of SERVER_RULES) {
    test(`server rule via the tool: ${rule}`, async ({ signIn, agent, as }) => {
      const ada = await as('ada');
      const direct = await ada.json('POST', '/bookings', { ...slot, ...change, attendees: [], private: false, requestKey: `direct-${rule}` });
      expect(direct.status, 'the rule must hold for a direct API call first').toBeGreaterThanOrEqual(400);
      expect(direct.body.error.code, 'and for this reason, not another one').toBe(code);
      await signIn('ada');
      await expect.poll(() => agent.names()).toContain('book_room');
      const result = await agent.call('book_room', { ...slot, ...change });
      expect(result.isError).toBe(true);
      expect(result.data.error.code).toBe(direct.body.error.code);
      expect(await ada.list({ mine: 'true', from: TODAY, status: 'pending,active,checked_in,cancelled,released,rejected' })).toEqual([]);
    });
  }

  test('an assistant may book the approval room: the booking is pending, not active', async ({ signIn, agent, as }) => {
    await signIn('cy');
    await expect.poll(() => agent.names()).toContain('book_room');
    const result = await agent.call('book_room', { ...slot, roomId: 'R-AURORA', start: '11:00', end: '12:00', attendeeCount: 10 });
    expect(result.isError, JSON.stringify(result.data)).toBe(false);
    expect(result.data.status).toBe('pending');
    expect((await (await as('fran')).get(result.data.id)).status).toBe('pending');
  });

  test('cancel_booking asks the person through requestUserInteraction, then cancels with the version it read', async ({ page, signIn, agent, as }) => {
    const ada = await as('ada');
    const booking = await ada.book({ title: 'Sprint review' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('cancel_booking');
    const sent = page.waitForRequest((r) => r.url().endsWith(`/bookings/${booking.id}/cancel`));
    const call = agent.call('cancel_booking', { bookingId: booking.id, reason: 'Moved online' });
    await expect(page.getByTestId('agent-confirm-intro')).toContainText('Sprint review');
    expect((await ada.get(booking.id)).status, 'nothing changes before the person answers').toBe('active');
    await page.getByTestId('agent-confirm-submit').click();
    const result = await call;
    expect(result.data).toEqual({ cancelled: true, id: booking.id, status: 'cancelled' });
    expect((await (await sent).allHeaders())['if-match']).toBe(`"${booking.version}"`);
    expect((await agent.log()).interactions).toBe(1);
    const stored = await ada.get(booking.id);
    expect(stored).toMatchObject({ status: 'cancelled', cancelReason: 'USER_CANCELLED' });
    // Soft delete: the row stays and is still listed when removed bookings are asked for.
    expect((await ada.list({ mine: 'true', from: TODAY, status: 'cancelled' })).map((b) => b.id)).toEqual([booking.id]);
  });

  for (const [how, decline] of [
    ['the Close button', async (page: import('@playwright/test').Page) => page.getByTestId('agent-confirm-close').click()],
    ['the Escape key', async (page: import('@playwright/test').Page) => page.keyboard.press('Escape')],
  ] as const) {
    test(`declining with ${how} returns cancelled:false and the server never hears of it`, async ({ page, signIn, agent, as }) => {
      const ada = await as('ada');
      const booking = await ada.book({ title: 'Keep me' });
      await signIn('ada');
      await expect.poll(() => agent.names()).toContain('cancel_booking');
      const posts: string[] = [];
      page.on('request', (r) => { if (r.method() !== 'GET' && r.url().includes('/api/')) posts.push(r.url()); });
      const call = agent.call('cancel_booking', { bookingId: booking.id });
      await expect(page.getByTestId('agent-confirm-intro')).toBeVisible();
      await decline(page);
      const result = await call;
      expect(result.data).toEqual({ cancelled: false, reason: 'The user declined.' });
      expect(posts).toEqual([]);
      expect(await ada.get(booking.id)).toMatchObject({ status: 'active', version: booking.version });
    });
  }

  test('an agent without requestUserInteraction still cannot cancel silently: the page asks', async ({ page, signIn, agent, as }) => {
    const booking = await (await as('ada')).book({ title: 'Ask anyway' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('cancel_booking');
    const call = agent.call('cancel_booking', { bookingId: booking.id }, false);
    await expect(page.getByTestId('agent-confirm-intro')).toContainText('Ask anyway');
    await page.getByTestId('agent-confirm-submit').click();
    expect((await call).data.cancelled).toBe(true);
    expect((await agent.log()).interactions).toBe(0);
  });

  test('a change made while the person is deciding wins: the cancel is refused as PRECONDITION_FAILED', async ({ page, signIn, agent, as }) => {
    const ada = await as('ada');
    const booking = await ada.book({ title: 'Original title' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('cancel_booking');
    const call = agent.call('cancel_booking', { bookingId: booking.id });
    await expect(page.getByTestId('agent-confirm-intro')).toBeVisible();
    const edit = await ada.json('PATCH', `/bookings/${booking.id}`, { title: 'Edited meanwhile' }, { 'If-Match': `"${booking.version}"` });
    expect(edit.status, JSON.stringify(edit.body)).toBe(200);
    await page.getByTestId('agent-confirm-submit').click();
    const result = await call;
    expect([result.isError, result.data.error.code]).toEqual([true, 'PRECONDITION_FAILED']);
    expect(await ada.get(booking.id)).toMatchObject({ status: 'active', title: 'Edited meanwhile', version: booking.version + 1 });
  });

  test('someone else\'s booking: the server refuses with FORBIDDEN and the booking stays', async ({ page, signIn, agent, as }) => {
    const bo = await as('bo');
    const theirs = await bo.book({ title: 'Bo\'s meeting' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('cancel_booking');
    const call = agent.call('cancel_booking', { bookingId: theirs.id });
    // The page still asks first (it cannot know the server's answer); confirming must not be enough.
    await page.getByTestId('agent-confirm-submit').click();
    const result = await call;
    expect([result.isError, result.data.error.code]).toEqual([true, 'FORBIDDEN']);
    expect((await bo.get(theirs.id)).status).toBe('active');
  });

  test('an unknown booking ID is BOOKING_NOT_FOUND and no confirm dialog is shown', async ({ page, signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('cancel_booking');
    const result = await agent.call('cancel_booking', { bookingId: 'BK-000000000000' });
    expect([result.isError, result.data.error.code]).toEqual([true, 'BOOKING_NOT_FOUND']);
    await expect(page.getByTestId('agent-confirm-intro')).toHaveCount(0);
  });

  test('a tool reference kept after sign-out is refused by the server: UNAUTHENTICATED, nothing stored', async ({ page, signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    expect(await agent.keep('book_room')).toBe(true);
    await page.getByTestId('sign-out').click();
    await expect.poll(() => agent.names()).toEqual([]);
    const result = await agent.callKept('book_room', slot);
    expect(result.isError).toBe(true);
    expect(['UNAUTHENTICATED', 'CSRF_TOKEN_INVALID']).toContain(result.data.error.code);
    expect(await (await as('fran')).list({ from: TODAY })).toEqual([]);
  });

  test('a session that expired server-side (cookies gone) makes the tool fail with UNAUTHENTICATED', async ({ page, signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    await page.context().clearCookies();
    const result = await agent.call('book_room', slot);
    expect([result.isError, result.data.error.code]).toEqual([true, 'UNAUTHENTICATED']);
    expect(await (await as('fran')).list({ from: TODAY })).toEqual([]);
  });

  test('the auditor has no write tools, and the server refuses an auditor write even if one were forged', async ({ page, signIn, agent, as }) => {
    await signIn('aud');
    await expect.poll(() => agent.names()).toContain('search_rooms');
    expect(await agent.names()).not.toContain('book_room');
    // Forge the call the tool would make, from the auditor's own page and session.
    const forged = await page.evaluate(async (body) => {
      const me = await (await fetch('/api/v1/auth/me')).json();
      const res = await fetch('/api/v1/bookings', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': me.csrfToken }, body: JSON.stringify(body) });
      return { status: res.status, body: await res.json() };
    }, { ...slot, attendees: [], private: false, requestKey: 'forged' });
    expect([forged.status, forged.body.error.code]).toEqual([403, 'FORBIDDEN']);
    expect(await (await as('fran')).list({ from: TODAY })).toEqual([]);
  });

  test('list_my_bookings returns exactly the server\'s list for this user: live by default, removed on request, nobody else\'s', async ({ signIn, agent, as }) => {
    const [ada, bo] = [await as('ada'), await as('bo')];
    const live = await ada.book({ title: 'Live one' });
    const gone = await ada.book({ roomId: 'R-DUNE', title: 'Gone one' });
    await ada.cancel(gone.id);
    await bo.book({ roomId: 'R-ATLAS', title: 'Not ada\'s' });
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('list_my_bookings');
    const ids = (r: { data: { bookings: { id: string }[] } }) => r.data.bookings.map((b) => b.id).sort();
    expect(ids(await agent.call('list_my_bookings', {}))).toEqual([live.id]);
    expect(ids(await agent.call('list_my_bookings', { includeRemoved: true }))).toEqual([live.id, gone.id].sort());
  });

  test('search_rooms agrees with the server\'s availability for the same slot', async ({ signIn, agent, as }) => {
    await (await as('bo')).book({ roomId: 'R-CEDAR' });
    const server = (await (await as('ada')).json('GET', `/rooms?${new URLSearchParams({ date: TODAY, start: '09:00', end: '10:00' })}`)).body.rooms;
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('search_rooms');
    const result = await agent.call('search_rooms', { date: TODAY, start: '09:00', end: '10:00' });
    const view = (rooms: { id: string; available: boolean }[]) => rooms.map((r) => [r.id, r.available]).sort();
    expect(view(result.data.rooms)).toEqual(view(server));
    expect(result.data.rooms.find((r: { id: string }) => r.id === 'R-CEDAR')).toMatchObject({ available: false, unavailableReason: 'booked' });
  });

  test('markup in a title booked by an agent is stored as text and shown as text', async ({ page, signIn, agent, as }) => {
    const title = '<img src=x onerror="window.__pwned=1">Planning';
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const result = await agent.call('book_room', { ...slot, title });
    expect((await (await as('ada')).get(result.data.id)).title).toBe(title);
    await page.goto('/#/bookings');
    const row = page.getByTestId('booking-list').getByTestId('booking-row');
    await expect(row).toContainText(title);
    await expect(row.locator('img')).toHaveCount(0);
    await settled(page);
    // Absence check: wait until the page has settled, then read once (retrying an absence passes at once).
    // eslint-disable-next-line no-restricted-syntax
    expect(await page.evaluate(() => (window as any).__pwned)).toBeUndefined();
  });
});
