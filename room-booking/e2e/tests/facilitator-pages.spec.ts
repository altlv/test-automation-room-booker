import { expect, settled, test, type ApiUser } from '../support/fixtures.ts';

// Reports (RPT), audit log (AUD-03), approvals (BR-18) and room administration (ROOM-04, ROOM-07) as a facilitator sees
// them. Expected numbers are worked out from the requirement and the bookings each test makes.
const cells = (text: string) => text.split('|').map((c) => c.trim());

async function clock(user: ApiUser, now: string) {
  expect((await user.json('POST', '/test/clock', { now })).status).toBe(200);
}

test.describe('Reports', () => {
  test('RPT-01, RPT-04: Atlas booked 7.25 of 29 open hours reads 25.0 %, on screen and in the CSV', async ({ page, signIn, as }) => {
    // The example in REQUIREMENTS.md: open 14.5 hours a day, 7.25 booked hours on Monday, none on Tuesday.
    const fran = await as('fran');
    await fran.book({ roomId: 'R-ATLAS', start: '09:00', end: '12:00' });
    await fran.book({ roomId: 'R-ATLAS', start: '13:00', end: '17:15' });
    await signIn('fran', '#/reports?kind=utilization&from=2027-01-04&to=2027-01-05');
    const atlas = page.getByTestId('report-row').filter({ hasText: 'Atlas' });
    await expect(atlas.getByRole('cell')).toHaveText(cells('Atlas | 29.0 | 7.3 | 25.0 % | 0.0 %'));
    const href = await page.getByTestId('report-csv').getAttribute('href');
    const [head, ...lines] = (await (await page.request.get(href!)).text()).trim().split(/\r?\n/).map((l) => l.split(','));
    const inCsv = Object.fromEntries(lines.find((l) => l.includes('Atlas'))!.map((v, i) => [head[i], v]));
    expect(inCsv).toMatchObject({ openMinutes: '1740', bookedMinutes: '435', bookedPercent: '25.0', checkedInPercent: '0.0' });
  });

  test('RPT-02: one no-show and one check-in is a 50.0 % no-show rate, per room and per organizer', async ({ page, signIn, as }) => {
    const [ada, bo] = [await as('ada'), await as('bo')];
    await ada.book({ start: '09:00', end: '10:00' });
    const attended = await bo.book({ start: '10:00', end: '11:00' });
    await clock(ada, '2027-01-04T09:55');
    expect((await bo.json('POST', `/bookings/${attended.id}/check-in`)).status).toBe(200);
    expect((await ada.json('POST', '/test/jobs/release-no-shows/run')).status).toBe(200);
    await signIn('aud', '#/reports?kind=no-shows&from=2027-01-04&to=2027-01-04');
    await expect(page.getByTestId('report-row')).toHaveCount(3);
    for (const line of ['Room: Cedar | 1 | 1 | 50.0 %', 'Organizer: Ada Lindqvist | 1 | 0 | 100.0 %', 'Organizer: Bo Marsh | 0 | 1 | 0.0 %']) {
      await expect(page.getByTestId('report-row').filter({ hasText: cells(line)[0] }).getByRole('cell')).toHaveText(cells(line));
    }
  });

  test('RPT-03: 5 of 12 seats is under half, 6 of 12 is not; a room without bookings has no share', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ attendeeCount: 5, start: '09:00', end: '10:00' });
    await ada.book({ attendeeCount: 6, start: '10:00', end: '11:00' });
    await signIn('fran', '#/reports?kind=right-sizing&from=2027-01-04&to=2027-01-04');
    await expect(page.getByTestId('report-row').filter({ hasText: 'Cedar' }).getByRole('cell')).toHaveText(cells('Cedar | 12 | 2 | 1 | 50.0 %'));
    await expect(page.getByTestId('report-row').filter({ hasText: 'Atlas' }).getByRole('cell')).toHaveText(cells('Atlas | 4 | 0 | 0 | –'));
  });
});

test('AUD-03: the audit log filters by what, who and date, and the form keeps showing the filter in use', async ({ page, signIn, as }) => {
  const [ada, bo, fran] = [await as('ada'), await as('bo'), await as('fran')];
  const booked = await ada.book({ start: '09:00', end: '10:00' });
  await bo.book({ start: '10:00', end: '11:00' });
  expect((await fran.json('PATCH', '/rooms/R-ATLAS', { name: 'Atlas West' })).status).toBe(200);
  await clock(fran, '2027-01-05T08:00');
  await ada.book({ date: '2027-01-06', start: '10:00', end: '11:00' });                 // same person and entity, next day
  await signIn('aud', '#/audit');
  await expect(page.getByTestId('audit-entity').getByRole('option')).toHaveText(                     // AUD-01's entities, each by name
    ['Any', 'booking', 'building', 'configuration', 'floor', 'room', 'user', 'closure', 'maintenance', 'series', 'waitlist', 'api_token', 'support']);
  await page.getByTestId('audit-entity').selectOption('booking');
  await page.getByTestId('audit-actor').fill('U-ADA');
  await page.getByTestId('audit-to').fill('04/01/2027');
  await page.getByTestId('audit-submit').click();
  await expect(page.getByTestId('audit-row')).toHaveCount(1);
  await expect(page.getByTestId('audit-row')).toContainText('BOOKING_CREATED');
  await expect(page.getByTestId('audit-row')).toContainText(booked.id);
  await expect(page.getByTestId('audit-entity')).toHaveValue('booking');
  await expect(page.getByTestId('audit-actor')).toHaveValue('U-ADA');
  await expect(page.getByTestId('audit-to')).toHaveValue('04/01/2027');
  await expect(page.getByTestId('audit-from')).toHaveValue('');
});

test('BR-18: Approvals lists what waits, and says so when nothing does', async ({ page, signIn, as }) => {
  const waiting = await (await as('cy')).book({ roomId: 'R-AURORA', start: '10:00', end: '11:00', title: 'Board meeting' });
  await signIn('fran', '#/approvals');
  await expect(page.getByTestId('approval-row')).toHaveCount(1);
  await expect(page.getByTestId('approvals-empty')).toBeHidden();
  await page.getByTestId('approve').click();
  await expect(page.getByTestId('approval-row')).toHaveCount(0);
  await expect(page.getByTestId('approvals-empty')).toBeVisible();
  expect((await (await as('fran')).get(waiting.id)).status).toBe('active');
});

test('VIEW-03: All bookings says "No bookings here" only when none match', async ({ page, signIn, as }) => {
  await (await as('ada')).book({ title: 'The only one' });
  await signIn('fran', '#/all');
  await expect(page.getByTestId('booking-row')).toHaveCount(1);
  await expect(page.getByTestId('bookings-empty')).toBeHidden();
  await page.getByTestId('all-building').selectOption('B-WEST');
  await page.getByTestId('all-submit').click();
  await expect(page.getByTestId('booking-row')).toHaveCount(0);
  await expect(page.getByTestId('bookings-empty')).toBeVisible();
});

for (const [name, hash, firstCall, change, row, wanted] of [
  ['All bookings', '#/all', /\/bookings\?(?!.*buildingId)/, ['all-building', 'B-WEST', 'all-submit'], 'booking-row', 'In Mill'],
  ['AUD-03: the audit log', '#/audit', /\/audit\?(?!.*entity)/, ['audit-entity', 'room', 'audit-submit'], 'audit-row', 'ROOM_UPDATED'],
] as const) {
  test(`${name} shows only what the filter in use matches, however late an earlier answer comes`, async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'In Cedar' });
    await ada.book({ title: 'In Mill', roomId: 'R-MILL', start: '11:00', end: '12:00' });
    expect((await (await as('fran')).json('PATCH', '/rooms/R-ATLAS', { name: 'Atlas West' })).status).toBe(200);
    let answerNow = () => {};
    const held = new Promise<void>((resolve) => { answerNow = resolve; });
    await page.route(firstCall, async (route) => { await held; await route.continue(); });
    await signIn('fran', hash);
    const [field, value, submit] = change;
    await page.getByTestId(field).selectOption(value);
    await page.getByTestId(submit).click();
    await expect(page.getByTestId(row)).toHaveCount(1);
    const late = page.waitForResponse(firstCall);
    answerNow();
    await late;
    await settled(page);
    await expect(page.getByTestId(row)).toHaveCount(1);
    await expect(page.getByTestId(row)).toContainText(wanted);
  });
}

test('SUP-07: a facility admin reopens a closed request, and both sides can write in it again', async ({ page, signIn, as }) => {
  const [ada, fran] = [await as('ada'), await as('fran')];
  const asked = (await ada.json('POST', '/support/requests', { topic: 'ROOM', subject: 'Projector', message: 'It flickers.', requestKey: 'k' })).body;
  expect((await fran.json('POST', `/support/requests/${asked.id}/close`, {})).status).toBe(200);
  await signIn('fran', `#/support?id=${asked.id}`);
  await expect(page.getByTestId('support-reply')).toHaveCount(0);
  await page.getByTestId('support-reopen').click();
  await expect(page.getByTestId('support-reopen')).toHaveCount(0);
  await expect(page.getByTestId('support-reply')).toBeVisible();
  await expect(page.getByTestId('support-message')).toHaveText([/It flickers\./]);                   // SUP-07: messages are kept
  expect((await ada.json('POST', `/support/requests/${asked.id}/messages`, { message: 'Again today.' })).status).toBe(200);
  const stored = (await fran.json('GET', `/support/requests/${asked.id}`)).body;
  expect([stored.status, stored.messages.map((m: { body: string }) => m.body)]).toEqual(['open', ['It flickers.', 'Again today.']]);
});

test.describe('ROOM-04: lowering a room\'s capacity below a future booking', () => {
  test('warns first; closing the warning changes nothing, confirming saves it and keeps the booking', async ({ page, signIn, as }) => {
    const [ada, fran] = [await as('ada'), await as('fran')];
    const big = await ada.book({ attendeeCount: 10, title: 'Ten people' });
    const capacity = async () => (await fran.json('GET', '/rooms')).body.rooms.find((r: { id: string }) => r.id === 'R-CEDAR').capacity;
    await signIn('fran', '#/admin');
    const edit = page.getByTestId('admin-room-row').filter({ hasText: 'Cedar' }).getByTestId('edit-room');
    const lower = async () => {
      await edit.click();
      await page.getByTestId('room-capacity').fill('6');
      await page.getByTestId('room-dialog-submit').click();
      await expect(page.getByTestId('capacity-confirm-intro')).toContainText('1 future booking(s) have more attendees than 6');
    };
    await lower();
    await page.getByTestId('capacity-confirm-close').click();
    await expect.poll(capacity).toBe(12);
    await page.goto('about:blank');
    await signIn('fran', '#/admin');
    await lower();
    await page.getByTestId('capacity-confirm-submit').click();
    await expect.poll(capacity).toBe(6);
    expect((await ada.get(big.id)).status).toBe('active');
  });

  test('any other refusal is shown in the dialog, with no "Proceed" offered', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    await signIn('fran', '#/admin');
    await page.getByTestId('admin-room-row').filter({ hasText: 'Cedar' }).getByTestId('edit-room').click();
    const lengths = page.getByTestId('room-max').getByRole('option');                                    // ROOM-07: 15 minutes to the whole day
    await expect(lengths).toHaveCount(58);
    await expect(lengths.first()).toHaveText('15 min');
    await expect(lengths.last()).toHaveText('14 h 30 min');
    await page.getByTestId('room-capacity').fill('0');
    await page.getByTestId('room-dialog-submit').click();
    await expect(page.getByTestId('room-dialog-error')).toContainText('capacity must be a whole number');
    await expect(page.getByTestId('capacity-confirm-submit')).toHaveCount(0);
    expect((await fran.json('GET', '/rooms')).body.rooms.find((r: { id: string }) => r.id === 'R-CEDAR').capacity).toBe(12);
  });
});
