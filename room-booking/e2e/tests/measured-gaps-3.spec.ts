import type { Page } from '@playwright/test';
import { expect, settled, test } from '../support/fixtures.ts';

// Page rules that a third random sample of small bugs (seed 3, 2026-12-28) showed nobody checked. The name says which rule.
const TUESDAY = '2027-01-05';
const mark = (page: Page) => page.evaluate(() => { (window as unknown as { stillHere?: boolean }).stillHere = true; });
const stillHere = (page: Page) => page.evaluate(() => (window as unknown as { stillHere?: boolean }).stillHere === true);

test.describe('Notifications', () => {
  test('NOTIF-03: "Mark all as read" empties the count and stays so after a reload', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    await ada.book({ title: 'First', start: '09:00', end: '10:00' });
    await ada.book({ title: 'Second', start: '10:00', end: '11:00' });
    await signIn('ada', '#/notifications');
    await expect(page.getByTestId('unread-count')).toHaveText('2');
    await page.getByTestId('read-all').click();
    await expect(page.getByTestId('mark-read')).toHaveCount(0);
    await expect(page.getByTestId('unread-count')).toHaveText('');
    await page.reload();
    await expect(page.getByTestId('notification')).toHaveCount(2);
    await expect(page.getByTestId('mark-read')).toHaveCount(0);
    expect((await ada.json('GET', '/me/notifications?unread=true')).body.unread).toBe(0);
  });

  test('NOTIF-03: somebody who does nothing sees a new notification counted within half a minute', async ({ page, signIn, as }) => {
    await page.clock.install();
    await signIn('ada', '#/find');
    await settled(page);
    await expect(page.getByTestId('unread-count')).toHaveText('');
    await (await as('bo')).book({ title: 'Come along', attendees: ['U-ADA'] });
    await page.clock.runFor(31_000);
    await expect(page.getByTestId('unread-count')).toHaveText('1');
  });

  test('NOTIF-04: only types that are always sent say so, and only those cannot be switched off', async ({ page, signIn, as }) => {
    const types = (await (await as('ada')).json('GET', '/me/notification-preferences')).body.preferences as { type: string; mandatory: boolean }[];
    expect(new Set(types.map((p) => p.mandatory)).size, 'there are both kinds').toBe(2);
    await signIn('ada', '#/settings');
    for (const { type, mandatory } of types) {
      const line = page.locator('label').filter({ has: page.getByTestId(`pref-${type}`) });
      await expect(line).toHaveText(mandatory ? /\(always sent\)$/ : /^(?!.*always sent)/);
      await expect(page.getByTestId(`pref-${type}`)).toBeEnabled({ enabled: !mandatory });
    }
  });
});

test.describe('Day view', () => {
  test('CAL-01: choosing another building shows its rooms on the same day', async ({ page, signIn }) => {
    await signIn('ada', `#/schedule?building=B-HQ&date=${TUESDAY}`);
    await expect(page.getByTestId('schedule-row')).toHaveCount(5);
    await page.getByTestId('schedule-building').selectOption('B-WEST');
    await expect(page.getByTestId('schedule-row')).toHaveCount(2);
    await expect(page.getByTestId('schedule-row').first()).toContainText('Mill');
    await expect(page.getByTestId('schedule-date')).toHaveValue('05/01/2027');
    await expect(page.getByTestId('schedule-building')).toHaveValue('B-WEST');
  });

  test('VIEW-15: a day that does not exist is refused with a message, and the day shown stays', async ({ page, signIn }) => {
    await signIn('ada', `#/schedule?building=B-HQ&date=${TUESDAY}`);
    await expect(page.getByTestId('schedule')).toContainText('Tue 5 Jan');
    await expect(page.getByTestId('schedule-error')).toHaveText('');
    await page.getByTestId('schedule-date').fill('31/02/2027');
    await page.getByTestId('schedule-date').blur();
    await expect(page.getByTestId('schedule-error')).toHaveText('Enter the date as DD/MM/YYYY, for example 05/01/2027.');
    await expect(page.getByTestId('schedule')).toContainText('Tue 5 Jan');
  });

  test('CAL-01, ROOM-06: maintenance covers exactly its time on the timeline', async ({ page, signIn, as }) => {
    const block = { date: TUESDAY, start: '12:00', end: '14:00', reason: 'Lamp' };
    expect((await (await as('fran')).json('POST', '/rooms/R-BOREAL/maintenance', block)).status).toBe(201);
    await signIn('ada', `#/schedule?building=B-HQ&date=${TUESDAY}`);
    const row = page.locator('[data-testid="schedule-row"][data-room-id="R-BOREAL"]');
    await expect(row.getByTestId('schedule-maintenance')).toBeVisible();
    const share = async () => {
      const [track, bar] = [(await row.locator('.track').boundingBox())!, (await row.getByTestId('schedule-maintenance').boundingBox())!];
      return [(bar.x - track.x) / track.width, bar.width / track.width].map((v) => Math.round(v * 100));
    };
    // Open 07:00-21:30, 870 minutes: 12:00 is 300 minutes in (34 %), and two hours are 120 of them (14 %).
    await expect.poll(share).toEqual([34, 14]);
  });
});

test.describe('Bookings', () => {
  test('BR-19: after somebody else changed the booking, the dialog stays open with the new version, and saving works', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const held = await ada.book({ title: 'Planning', date: TUESDAY, start: '10:00', end: '11:00' });
    await signIn('ada', '#/bookings');
    await page.getByTestId('edit-booking').click();
    await page.getByTestId('edit-start').selectOption('14:00');
    await page.getByTestId('edit-end').selectOption('15:00');
    expect((await (await as('cy')).json('PATCH', `/bookings/${held.id}`, { title: 'Changed by Cy' })).status).toBe(200);
    await page.getByTestId('edit-dialog-submit').click();
    await expect(page.getByTestId('edit-dialog-intro')).toContainText('Someone else changed this booking.');
    await expect(page.getByTestId('edit-meeting-title')).toHaveValue('Changed by Cy');
    await settled(page);
    await expect(page.getByRole('dialog')).toBeVisible();
    expect(await ada.get(held.id)).toMatchObject({ title: 'Changed by Cy', start: '10:00' });
    await page.getByTestId('edit-start').selectOption('14:00');
    await page.getByTestId('edit-end').selectOption('15:00');
    await page.getByTestId('edit-dialog-submit').click();
    await expect(page.getByRole('dialog')).toBeHidden();
    expect(await ada.get(held.id)).toMatchObject({ title: 'Changed by Cy', start: '14:00' });
  });

  test('CAL-06: both Close buttons of the history close it', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ title: 'Planning' });
    await signIn('ada', '#/bookings');
    for (const button of ['submit', 'close']) {
      await page.getByTestId('booking-history').click();
      await expect(page.getByTestId('history-entry')).toHaveCount(1);
      await page.getByTestId(`history-dialog-${button}`).click();
      await expect(page.getByRole('dialog')).toBeHidden();
    }
  });

  test('BR-18: approving says so', async ({ page, signIn, as }) => {
    const waiting = await (await as('cy')).book({ roomId: 'R-AURORA', start: '10:00', end: '11:00' });
    await signIn('fran', '#/approvals');
    await page.getByTestId('approve').click();
    await expect(page.getByTestId('toast')).toHaveText('Booking approved');
    expect((await (await as('fran')).get(waiting.id)).status).toBe('active');
  });
});

test('SRCH-07: "Find a time" lists free slots on the page itself, without loading it anew', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await page.getByTestId('find-time-toggle').click();
  await mark(page);
  const address = page.url();
  await page.getByTestId('ft-submit').click();
  await expect(page.getByTestId('ft-slot')).toHaveCount(10);
  await settled(page);
  await expect.poll(() => stillHere(page)).toBe(true);
  expect(page.url()).toBe(address);
});

test('VIEW-15: a slash too many while typing a date is left out', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  const date = page.getByTestId('search-date');
  for (const [typed, shown] of [['/05/01/2027', '05/01/2027'], ['05//01/2027', '05/01/2027'], ['05/01/2027/', '05/01/2027']]) {
    await date.fill('');
    await date.pressSequentially(typed);
    await expect(date).toHaveValue(shown);
  }
});

test.describe('Rooms and support', () => {
  test('ROOM-06: adding maintenance says how many bookings stay and how many were cancelled', async ({ page, signIn, as }) => {
    const [ada, fran] = [await as('ada'), await as('fran')];
    const held = await ada.book({ roomId: 'R-CEDAR', date: TUESDAY, start: '12:00', end: '13:00' });
    await signIn('fran', '#/admin?section=rooms');
    const add = async (cancel: boolean) => {
      await page.locator('[data-testid="admin-room-row"][data-room-id="R-CEDAR"]').getByTestId('add-maintenance').click();
      await page.getByTestId('maint-date').fill('05/01/2027');
      await page.getByTestId('maint-reason').fill('Lamp');
      await page.getByTestId('maint-cancel').setChecked(cancel);
      await page.getByTestId('maintenance-dialog-submit').click();
    };
    await add(false);
    await expect(page.getByTestId('toast')).toHaveText('Maintenance added; 1 overlapping booking(s) kept, 0 cancelled');
    expect((await fran.get(held.id)).status).toBe('active');
    await add(true);
    await expect(page.getByTestId('toast')).toHaveText('Maintenance added; 0 overlapping booking(s) kept, 1 cancelled');
    expect((await fran.get(held.id)).status).toBe('cancelled');
  });

  test('ROOM-05: rooms in service are green in the list, those out of service red', async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/rooms/R-DUNE/deactivate')).status).toBe(200);
    await signIn('fran', '#/admin?section=rooms');
    const state = (id: string) => page.locator(`[data-testid="admin-room-row"][data-room-id="${id}"]`).getByTestId('entry-status');
    await expect(state('R-CEDAR')).toHaveClass(/\bfree\b/);
    await expect(state('R-DUNE')).toHaveClass(/\bbusy\b/);
    await expect(state('R-DUNE')).not.toHaveText('Active');
  });

  test('SUP-01, SUP-05: a request about a room names it in the inbox and in the own list, others name none', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    for (const body of [{ topic: 'ROOM', roomId: 'R-CEDAR', subject: 'Projector' }, { topic: 'OTHER', subject: 'Scarf' }]) {
      expect((await ada.json('POST', '/support/requests', { ...body, message: 'Help', requestKey: body.subject })).status).toBe(201);
    }
    const about = (subject: string) => page.getByTestId('support-row').filter({ hasText: subject }).getByRole('cell').first();
    for (const [who, hash] of [['ada', '#/help'], ['fran', '#/support']] as const) {
      await page.goto('about:blank');                                                 // a new person starts with a new page
      await signIn(who, hash);
      await expect(about('Projector')).toHaveText(/^Projector\s*Cedar$/);
      await expect(about('Scarf')).toHaveText('Scarf');
    }
  });
});

test('AC-03, WS-01: a new workshop seat is "Reserved", the same key again is "Already reserved"', async ({ page, signIn }) => {
  await signIn('bo', '#/workshops');
  await page.getByTestId('reserve-session').selectOption('CT-101');                      // waits until the workshops are listed
  await page.getByTestId('reserve-alias').fill('Bo');
  await page.getByTestId('reserve-key').fill('seat-1');
  await page.getByTestId('reserve-submit').click();
  const id = (await page.getByTestId('reservation-id').textContent())!;
  await expect(page.getByTestId('toast')).toHaveText(`Reserved ${id}`);
  await page.getByTestId('reserve-submit').click();
  await expect(page.getByTestId('toast')).toHaveText(new RegExp(`^Already reserved with this key: ${id}`));
});
