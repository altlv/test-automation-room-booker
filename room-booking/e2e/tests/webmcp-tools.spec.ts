import { expect, test, TODAY } from '../support/fixtures.ts';

// AGENT-01..05, the page side of WebMCP. The page is the "server" of its tools: it decides which tools exist for the
// signed-in role, describes them with JSON Schema, validates arguments itself (browsers do not), returns MCP-shaped
// results, and withdraws the tools on sign-out. support/agent-polyfill.js plays the browser's WebMCP host.
const READ = ['list_my_bookings', 'open_floor_view', 'search_rooms'];
const WRITE = ['book_room', 'cancel_booking'];
const FACILITATOR = ['show_removed_bookings'];
const EXPECTED = {
  ada: [...READ, ...WRITE].sort(),
  cy: [...READ, ...WRITE].sort(),
  fran: [...READ, ...WRITE, ...FACILITATOR].sort(),
  aud: [...READ, ...FACILITATOR].sort(),
} as const;

test.describe('WebMCP: the page\'s tools', { tag: '@webmcp' }, () => {
  for (const [user, tools] of Object.entries(EXPECTED)) {
    test(`${user} gets exactly the tools their role allows`, async ({ page, signIn, agent }) => {
      await signIn(user as keyof typeof EXPECTED);
      await expect.poll(() => agent.names()).toEqual(tools);
      expect((await page.locator('html').getAttribute('data-webmcp'))!.split(' ').sort()).toEqual(tools);
    });
  }

  test('every tool definition is a usable MCP tool: name, description, object schema, required ⊆ properties, honest hints', async ({ signIn, agent }) => {
    await signIn('fran');
    await expect.poll(() => agent.names()).toHaveLength(6);
    for (const tool of await agent.definitions()) {
      expect(tool.name).toMatch(/^[a-z][a-z_]{2,63}$/);
      expect(tool.description.length, tool.name).toBeGreaterThan(20);
      expect(tool.inputSchema.type, tool.name).toBe('object');
      for (const name of tool.inputSchema.required ?? []) expect(Object.keys(tool.inputSchema.properties), tool.name).toContain(name);
      const readOnly = tool.annotations.readOnlyHint === true;
      expect(readOnly, `${tool.name} readOnlyHint`).toBe(!WRITE.includes(tool.name));
      expect(tool.annotations.destructiveHint === true, `${tool.name} destructiveHint`).toBe(tool.name === 'cancel_booking');
    }
  });

  test('the schemas\' enums are the server\'s rooms and buildings, not a stale copy', async ({ signIn, agent, as }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const ada = await as('ada');
    const rooms = (await ada.json('GET', '/rooms')).body.rooms.map((r: { id: string }) => r.id).sort();
    const buildings = (await ada.json('GET', '/buildings')).body.buildings.map((b: { id: string }) => b.id).sort();
    expect([...(await agent.definition('book_room')).inputSchema.properties.roomId.enum].sort()).toEqual(rooms);
    expect([...(await agent.definition('open_floor_view')).inputSchema.properties.buildingId.enum].sort()).toEqual(buildings);
  });

  test('bad arguments are refused with every problem listed, before any request reaches the server', async ({ page, signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('book_room');
    const calls: string[] = [];
    page.on('request', (r) => { if (r.url().includes('/api/')) calls.push(r.url()); });
    const result = await agent.call('book_room', { roomId: 'R-NOPE', date: '04.01.2027', start: '9:00', title: 'x', attendeeCount: 0, colour: 'red' });
    expect(result.isError).toBe(true);
    expect(result.data.error.code).toBe('INVALID_ARGUMENTS');
    for (const problem of ['end is required', 'roomId must be one of', 'date has the wrong format', 'start has the wrong format',
      'attendeeCount must be at least 1', 'colour is not a known argument']) expect(result.data.error.message).toContain(problem);
    expect(calls).toEqual([]);
  });

  // AGENT-03, like the two tests above: a bad call never reaches the server.
  for (const [label, args] of [['a string', 'R-CEDAR'], ['an array', ['R-CEDAR']], ['null', null]] as const) {
    test(`arguments that are ${label} instead of an object are refused`, async ({ signIn, agent }) => {
      await signIn('ada');
      await expect.poll(() => agent.names()).toContain('search_rooms');
      const result = await agent.call('search_rooms', args);
      expect(result.isError).toBe(true);
      expect(result.data.error.code).toBe('INVALID_ARGUMENTS');
    });
  }

  test('wrong types are refused per argument: a number where a string is expected, a string where an integer is', async ({ signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('search_rooms');
    const result = await agent.call('search_rooms', { date: 20270104, start: '09:00', end: '10:00', minCapacity: '4' });
    expect(result.data.error.message).toContain('date must be string');
    expect(result.data.error.message).toContain('minCapacity must be integer');
  });

  test('signing out withdraws every tool through the AbortSignal; signing in as someone else registers their set, with no duplicates', async ({ page, signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toEqual(EXPECTED.ada);
    await page.getByTestId('sign-out').click();
    await expect.poll(() => agent.names()).toEqual([]);
    await expect(page.locator('html')).not.toHaveAttribute('data-webmcp');
    expect((await agent.log()).removed.sort()).toEqual(EXPECTED.ada);
    // The sign-in form with the seeded demo credential (seed.json), so the real sign-in path registers the tools too.
    await page.getByTestId('signin-username').fill('fran');
    await page.getByTestId('signin-password').fill('fran-demo-pass');
    await page.getByTestId('signin-submit').click();
    await expect.poll(() => agent.names()).toEqual(EXPECTED.fran);
    expect((await agent.log()).duplicates).toEqual([]);
  });

  test('switching language re-registers the same tools without tripping the duplicate-name rule', async ({ page, signIn, agent }) => {
    const warnings: string[] = [];
    page.on('console', (m) => { if (m.type() === 'warning') warnings.push(m.text()); });
    await signIn('ada');
    await expect.poll(() => agent.names()).toEqual(EXPECTED.ada);
    await page.getByTestId('language').selectOption('de');
    await expect(page.getByTestId('nav')).toContainText('Raum');
    await expect.poll(async () => (await agent.log()).registered.length).toBe(EXPECTED.ada.length * 2);
    expect(await agent.names()).toEqual(EXPECTED.ada);
    expect((await agent.log()).duplicates).toEqual([]);
    expect(warnings.filter((w) => w.includes('WebMCP'))).toEqual([]);
  });

  test('without WebMCP in the browser nothing is registered and Settings says so', async ({ page, signIn }) => {
    await signIn('ada', '#/settings');
    await expect(page.getByTestId('agent-tools')).toContainText('does not offer WebMCP');
    await expect(page.locator('html')).not.toHaveAttribute('data-webmcp');
  });

  test('with WebMCP, Settings lists the registered tools', async ({ page, signIn, agent }) => {
    await signIn('ada', '#/settings');
    await expect.poll(() => agent.names()).toEqual(EXPECTED.ada);
    for (const name of EXPECTED.ada) await expect(page.getByTestId('agent-tools')).toContainText(name);
  });

  // AGENT-05
  test('every result has the MCP content shape with JSON text', async ({ signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('search_rooms');
    const ok = await agent.call('search_rooms', { date: TODAY, start: '09:00', end: '10:00' });
    expect(ok.isError).toBe(false);
    expect(ok.raw.content).toHaveLength(1);
    expect(Array.isArray(ok.data.rooms)).toBe(true);
  });

  test('open_floor_view takes the agent to the floor view for that building and slot', async ({ page, signIn, agent }) => {
    await signIn('ada');
    await expect.poll(() => agent.names()).toContain('open_floor_view');
    const result = await agent.call('open_floor_view', { buildingId: 'B-NORTH', date: TODAY, start: '10:00', end: '11:00' });
    expect(result.data.opened).toContain('#/floors?');
    await expect(page).toHaveURL(/#\/floors\?.*buildingId=B-NORTH.*start=10%3A00/);
    await expect(page.getByTestId('floor-room')).toHaveText([/Aurora boardroom/, /Fjord/]);
  });

  test('open_floor_view refuses an unknown building and stays where it is', async ({ page, signIn, agent }) => {
    await signIn('ada', '#/bookings');
    await expect.poll(() => agent.names()).toContain('open_floor_view');
    const result = await agent.call('open_floor_view', { buildingId: 'B-MOON' });
    expect(result.isError).toBe(true);
    await expect(page).toHaveURL(/#\/bookings$/);
  });

  test('show_removed_bookings flips the All bookings filter the same way the checkbox does', async ({ page, signIn, agent, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'Live' });
    await ada.cancel((await ada.book({ roomId: 'R-DUNE', title: 'Gone' })).id);
    await signIn('fran', '#/all');
    const rows = page.getByTestId('all-booking-list').getByTestId('booking-row');
    await expect(rows).toHaveCount(1);
    await expect.poll(() => agent.names()).toContain('show_removed_bookings');
    expect((await agent.call('show_removed_bookings', { shown: true })).data.removedShown).toBe(true);
    await expect(rows).toHaveCount(2);
    await expect(page.getByTestId('all-show-removed')).toBeChecked();
    await agent.call('show_removed_bookings', { shown: false });
    await expect(rows).toHaveCount(1);
  });
});
