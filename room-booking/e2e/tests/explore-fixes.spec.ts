import { expect, settled, test } from '../support/fixtures.ts';

// Regression tests for the findings of the 2026-12-20 exploratory sessions as an attendee and as a facility admin
// (EXPLORATORY.md, E-01..E-07). Each test fails on the code as it was before its fix.

test.describe('E-01 / VIEW-12: Find a room opens at a bookable time', () => {
  test('at 09:30 office time the search starts at 09:45-10:45 and the first results can be booked', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    expect((await fran.json('POST', '/test/clock', { now: '2027-01-04T09:30' })).status).toBe(200);
    await signIn('ada', '#/find');
    await expect(page.getByTestId('search-start')).toHaveValue('09:45');
    await expect(page.getByTestId('search-end')).toHaveValue('10:45');
    await page.getByRole('button', { name: 'Search' }).click();
    await expect(page.getByTestId('book-room').first()).toBeVisible();
    await expect(page.getByText('In the past')).toHaveCount(0);
  });

  test('in the afternoon the search starts at the next quarter hour too (14:07 gives 14:15-15:15)', async ({ page, signIn, as }) => {
    expect((await (await as('fran')).json('POST', '/test/clock', { now: '2027-01-04T14:07' })).status).toBe(200);
    await signIn('bo', '#/find');
    await expect(page.getByTestId('search-start')).toHaveValue('14:15');
    await expect(page.getByTestId('search-end')).toHaveValue('15:15');
  });

  test('before 09:00 the usual 09:00-10:00 stays', async ({ page, signIn }) => {
    await signIn('ada', '#/find');                                          // the fixture clock is 08:00
    await expect(page.getByTestId('search-start')).toHaveValue('09:00');
    await expect(page.getByTestId('search-end')).toHaveValue('10:00');
  });
});

test.describe('E-02 / VIEW-10: times are office time whatever the browser time zone', () => {
  test.use({ timezoneId: 'Asia/Tokyo' });                                    // 8 hours ahead of Berlin in January

  test('the header clock, notifications and the audit log all say 08:00, not 16:00', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ start: '11:00', end: '12:00', title: 'Tokyo check' });
    await signIn('ada', '#/notifications');
    await expect(page.getByTestId('clock')).toContainText('08:00');
    const note = page.getByTestId('notification').filter({ hasText: 'Booked: Tokyo check' });
    await expect(note).toContainText('4 Jan 2027, 08:00');
    await expect(note).not.toContainText('16:00');
    await page.goto('about:blank');
    await signIn('fran', '#/audit');
    await expect(page.getByTestId('audit-row').first()).toContainText('08:00');
  });
});

test.describe('E-02 / VIEW-10: a support conversation is in office time too', () => {
  test.use({ timezoneId: 'Asia/Tokyo' });

  test('the message time reads 08:00 (office), not 16:00 (Tokyo)', async ({ page, signIn, as }) => {
    const { body } = await (await as('ada')).json('POST', '/support/requests', {
      topic: 'OTHER', subject: 'Time check', message: 'What time is it?', requestKey: 'tz-1' });
    await signIn('ada', `#/help?id=${body.id}`);
    const stamp = page.getByTestId('support-thread').getByTestId('support-message').first();
    await expect(stamp).toContainText('4 Jan 2027, 08:00');
    await expect(stamp).not.toContainText('16:00');
  });
});

test.describe('E-03 / NOTIF-06: notifications link to what they are about', () => {
  test('a booking notification links to My bookings and holds no raw path', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ start: '11:00', end: '12:00', title: 'Linked' });
    await signIn('ada', '#/notifications');
    const note = page.getByTestId('notification').filter({ hasText: 'Booked: Linked' });
    await expect(note).not.toContainText('/#');
    await note.getByTestId('notification-link').click();
    await expect(page).toHaveURL(/#\/bookings/);
    await expect(page.getByTestId('booking-row').filter({ hasText: 'Linked' })).toBeVisible();
  });
});

test.describe('E-03 / NOTIF-06: the check-in reminder (the notification the finding was about)', () => {
  test('the reminder reads as a sentence and links to My bookings, with no raw path or booking ID', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const booked = await ada.book({ start: '10:00', end: '11:00', title: 'Reminded' });
    expect((await ada.json('POST', '/test/clock', { now: '2027-01-04T09:45' })).status).toBe(200);
    expect((await ada.json('POST', '/test/jobs/send-reminders/run')).body.changed).toEqual([booked.id]);
    await signIn('ada', '#/notifications');
    const note = page.getByTestId('notification').filter({ hasText: 'Starting soon' });
    await expect(note).toContainText('Reminded in Cedar on 2027-01-04 10:00-11:00 starts at 10:00. Check-in opens at 09:50 in My bookings.');
    await expect(note).not.toContainText('/#');
    await expect(note).not.toContainText(booked.id);
    await note.getByTestId('notification-link').click();
    await expect(page.getByTestId('booking-row').filter({ hasText: 'Reminded' }).getByTestId('check-in-from')).toHaveText('Check-in from 09:50');
  });
});

test.describe('E-04 / VIEW-13: Check in only while check-in is open', () => {
  test('before the window the row says when it opens; at the opening minute the button appears and works', async ({ page, signIn, as }) => {
    const ada = await as('ada');
    const booked = await ada.book({ start: '10:00', end: '11:00', title: 'Stand-up' });
    expect(booked).toMatchObject({ checkInOpen: false, checkInOpensAt: '09:50' });
    await signIn('ada', '#/bookings');
    const row = page.getByTestId('booking-row').filter({ hasText: 'Stand-up' });
    await expect(row.getByTestId('check-in')).toHaveCount(0);
    await expect(row.getByTestId('check-in-from')).toHaveText('Check-in from 09:50');

    expect((await ada.json('POST', '/test/clock', { now: '2027-01-04T09:50' })).status).toBe(200);
    await page.reload();
    await row.getByTestId('check-in').click();
    await expect(row.getByTestId('status')).toHaveText('Checked in');
    expect((await ada.get(booked.id)).status).toBe('checked_in');
  });
});

test.describe('E-05 / VIEW-11: signing out leaves nothing of the previous user in the page', () => {
  test('a booking draft, the colleague list and the menu are gone after sign-out', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.getByTestId('book-room').first().click();
    await page.getByRole('dialog').getByLabel('Meeting title').fill('Secret project kickoff');
    await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
    await page.getByTestId('sign-out').click();
    await expect(page.getByLabel('Username')).toBeVisible();
    const left = await page.evaluate(() => ({
      dialog: document.querySelector('#dialog')!.innerHTML,
      nav: document.querySelector('#nav')!.innerHTML,
      page: document.body.innerHTML,
    }));
    expect(left.dialog).toBe('');
    expect(left.nav).toBe('');
    expect(left.page).not.toContain('Secret project kickoff');
    expect(left.page).not.toContain('Bo Marsh');                              // the colleague directory
  });
});

test.describe('E-05 / VIEW-11: a half-written support message does not survive sign-out', () => {
  test('the new-request dialog and its text are gone after sign-out', async ({ page, signIn }) => {
    await signIn('ada', '#/help');
    await page.getByTestId('support-new-button').click();
    await page.getByRole('dialog').getByTestId('support-message').fill('My manager is impossible to work with');
    await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
    await page.getByTestId('sign-out').click();
    await expect(page.getByLabel('Username')).toBeVisible();
    await expect(page.locator('#dialog')).toBeEmpty();
    await settled(page);
    // Absence check: wait until the page has settled, then read once (retrying an absence passes at once).
    // eslint-disable-next-line no-restricted-syntax
    expect(await page.content()).not.toContain('impossible to work with');
  });
});

test.describe('E-06 / VIEW-09: the admin menu fits on a tablet too', () => {
  test.use({ viewport: { width: 800, height: 1024 } });

  test('at 800 px every menu item is inside the window', async ({ page, signIn }) => {
    await signIn('fran', '#/find');
    const outside = await page.getByTestId('nav').evaluate((el) =>
      [...el.querySelectorAll('a')].filter((a) => a.getBoundingClientRect().right > window.innerWidth).map((a) => a.textContent));
    expect(outside).toEqual([]);
  });
});

test.describe('E-06 / VIEW-09: the admin menu fits at 1024 px', () => {
  test.use({ viewport: { width: 1024, height: 768 } });

  test('every menu item is inside the window, none needs sideways scrolling', async ({ page, signIn }) => {
    await signIn('fran', '#/find');
    const nav = page.getByTestId('nav');
    await expect(nav.getByRole('link')).toHaveCount(15);
    const { overflow, outside } = await nav.evaluate((el) => ({
      overflow: el.scrollWidth - el.clientWidth,
      outside: [...el.querySelectorAll('a')].filter((a) => a.getBoundingClientRect().right > window.innerWidth).map((a) => a.textContent),
    }));
    expect(outside).toEqual([]);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});

test.describe('E-07 / VIEW-14: the audit log names people', () => {
  test('the auditor sees names too, also for support actions', async ({ page, signIn, as }) => {
    await (await as('bo')).json('POST', '/support/requests', { topic: 'OTHER', subject: 'Audit me', message: 'x', requestKey: 'aud-1' });
    await signIn('aud', '#/audit');
    const who = page.getByTestId('audit-row').filter({ hasText: 'SUPPORT_CREATED' }).getByTestId('audit-actor-name');
    await expect(who).toHaveText('Bo Marsh');
    await expect(who).toHaveAttribute('title', 'U-BO');
  });

  test('the Who column shows the display name, with the user ID in the tooltip', async ({ page, signIn, as }) => {
    await (await as('ada')).book({ start: '11:00', end: '12:00', title: 'Audited' });
    await signIn('fran', '#/audit');
    const who = page.getByTestId('audit-row').filter({ hasText: 'BOOKING_CREATED' }).getByTestId('audit-actor-name');
    await expect(who).toHaveText('Ada Lindqvist');
    await expect(who).toHaveAttribute('title', 'U-ADA');
  });
});

test.describe('E-11: inviting colleagues is a list of checkboxes, not a Ctrl-click list', () => {
  test('Ada ticks Bo and Cy; the booking stores both, and Change shows them ticked', async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.locator('[data-testid="room-row"][data-room-id="R-CEDAR"]').getByTestId('book-room').click();
    const invite = page.getByRole('group', { name: 'Invite colleagues' });
    await expect(invite.getByRole('checkbox')).toHaveCount(4);                // everyone but Ada
    await expect(page.locator('#dialog select[multiple]')).toHaveCount(0);
    await page.getByTestId('book-meeting-title').fill('Planning');
    await page.getByTestId('book-attendees').fill('3');                    // Ada plus the two she invites
    await invite.getByRole('checkbox', { name: 'Bo Marsh' }).check();
    await invite.getByRole('checkbox', { name: 'Cy Okafor' }).check();
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('toast')).toContainText('Booked Cedar');
    const [booking] = (await (await as('ada')).list({ mine: 'true', from: '2027-01-04' })).filter((b) => b.title === 'Planning');
    expect(((booking.attendees ?? []) as { id: string }[]).map((a) => a.id).sort()).toEqual(['U-BO', 'U-CY']);
    await page.goto('/#/bookings');
    await page.getByTestId('booking-row').filter({ hasText: 'Planning' }).getByRole('button', { name: 'Change' }).click();
    const again = page.getByRole('group', { name: 'Invite colleagues' });
    await expect(again.getByRole('checkbox', { name: 'Bo Marsh' })).toBeChecked();
    await expect(again.getByRole('checkbox', { name: 'Cy Okafor' })).toBeChecked();
    await expect(again.getByRole('checkbox', { name: 'Fran Duval' })).not.toBeChecked();
  });
});

test.describe('E-12: booking messages name the room and time, never the internal booking ID', () => {
  test('booking and cancelling say what happened in words, and it did happen', async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.locator('[data-testid="room-row"][data-room-id="R-BOREAL"]').getByTestId('book-room').click();
    await page.getByTestId('book-meeting-title').fill('Retro');
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('toast')).toHaveText('Booked Boreal 09:00–10:00');
    await page.goto('/#/bookings');
    await page.getByTestId('booking-row').filter({ hasText: 'Retro' }).getByRole('button', { name: 'Cancel' }).click();
    await page.getByTestId('cancel-dialog-submit').click();
    await expect(page.getByTestId('toast')).toHaveText('Cancelled Boreal Mon 4 Jan 09:00–10:00');
    // BR-12: the message alone proves nothing; the booking is cancelled and the slot is free again.
    const ada = await as('ada');
    expect((await ada.list({ mine: 'true' })).map((b) => [b.title, b.status])).toEqual([['Retro', 'cancelled']]);
    await ada.book({ roomId: 'R-BOREAL', start: '09:00', end: '10:00' });
  });
});
