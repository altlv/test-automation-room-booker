import { expect, settled, test, TODAY } from '../support/fixtures.ts';

// VIEW-08: the 3D floor view. Every tile is a real button; its colour, label and disabled state must agree with what
// the server says about the room for the chosen slot.
const tile = (page: import('@playwright/test').Page, roomId: string) => page.locator(`[data-testid="floor-room"][data-room-id="${roomId}"]`);
const floorsUrl = (q: Record<string, string>) => `#/floors?${new URLSearchParams({ buildingId: 'B-HQ', date: TODAY, start: '09:00', end: '10:00', ...q })}`;

test.describe('floor view', () => {
  test('a click on the middle of any room lands on that room, in every browser engine', async ({ page, signIn }) => {
    // Found 2026-12-21 when the suite first ran in WebKit: the floors shared one layout cell and were lifted apart
    // only by 3D depth, which WebKit ignores when it decides what a click hit, so clicks landed on the bottom floor.
    await signIn('ada', floorsUrl({}));
    const ids = ['R-EMBER', 'R-CEDAR', 'R-DUNE', 'R-ATLAS', 'R-BOREAL'];
    await expect(page.getByTestId('floor-room')).toHaveCount(ids.length);
    for (const id of ids) {
      await expect.poll(async () => {
        const box = (await tile(page, id).boundingBox())!;
        return page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.closest('[data-room-id]')?.getAttribute('data-room-id'),
          [box.x + box.width / 2, box.y + box.height / 2]);
      }, { message: `centre of ${id}` }).toBe(id);
    }
  });

  test('stacks the building\'s floors top first, each with its own rooms', async ({ page, signIn }) => {
    await signIn('ada', floorsUrl({}));
    const floors = page.getByTestId('floor');
    await expect(floors).toHaveCount(3);
    await expect.poll(() => floors.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.floor))).toEqual(['3', '2', '1']);
    await expect(floors.nth(0).getByTestId('floor-room')).toHaveText([/Ember/]);
    await expect(floors.nth(1).getByTestId('floor-room')).toHaveText([/Cedar/, /Dune/]);
    await expect(floors.nth(2).getByTestId('floor-room')).toHaveText([/Atlas/, /Boreal/]);
    await expect(tile(page, 'R-CEDAR')).toHaveAccessibleName('Cedar 12 seats, Free');
  });

  test('a room booked on the server shows as busy and cannot be clicked into a booking', async ({ page, signIn, as }) => {
    const bo = await as('bo');
    await bo.book({ roomId: 'R-CEDAR', start: '09:00', end: '10:00' });
    await signIn('ada', floorsUrl({}));
    await expect(tile(page, 'R-CEDAR')).toHaveAttribute('data-status', 'busy');
    await expect(tile(page, 'R-CEDAR')).toHaveAttribute('aria-disabled', 'true');
    await expect(tile(page, 'R-CEDAR')).toHaveAccessibleName(/Cedar 12 seats, .*book/i);
    await expect(tile(page, 'R-DUNE')).toHaveAttribute('data-status', 'free');
    // force: the tile is aria-disabled, so a normal click would wait; the point is that clicking it does nothing.
    // eslint-disable-next-line playwright/no-force-option
    await tile(page, 'R-CEDAR').click({ force: true });
    await expect(page.getByRole('dialog')).toBeHidden();
  });

  test('the slot boundary is exclusive: a booking ending at 10:00 leaves 10:00-11:00 free', async ({ page, signIn, as }) => {
    await (await as('bo')).book({ roomId: 'R-CEDAR', start: '09:00', end: '10:00' });
    await signIn('ada', floorsUrl({ start: '10:00', end: '11:00' }));
    await expect(tile(page, 'R-CEDAR')).toHaveAttribute('data-status', 'free');
  });

  test('a free tile opens the booking dialog for that room and slot; booking it turns the tile busy', async ({ page, signIn, as }) => {
    await signIn('ada', floorsUrl({ start: '11:00', end: '12:00' }));
    await tile(page, 'R-DUNE').click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText('Dune');
    await expect(page.getByTestId('book-start')).toHaveValue('11:00');
    await expect(page.getByTestId('book-end')).toHaveValue('12:00');
    await page.getByTestId('book-meeting-title').fill('Floor view booking');
    const created = page.waitForResponse((r) => r.url().endsWith('/api/v1/bookings') && r.request().method() === 'POST');
    await page.getByTestId('book-dialog-submit').click();
    expect((await created).status()).toBe(201);
    await expect(tile(page, 'R-DUNE')).toHaveAttribute('data-status', 'busy');
    const stored = await (await as('ada')).list({ mine: 'true', from: TODAY });
    expect(stored.map((b) => [b.roomId, b.start, b.end, b.title, b.status])).toEqual([['R-DUNE', '11:00', '12:00', 'Floor view booking', 'active']]);
  });

  test('keyboard only: Tab reaches a tile and Enter opens its booking dialog', async ({ page, signIn }) => {
    await signIn('ada', floorsUrl({}));
    // The tiles arrive after the page: Tab before they exist moves focus past them (seen once on a macOS CI runner).
    await settled(page);
    await expect(tile(page, 'R-EMBER')).toBeVisible();
    await page.getByTestId('floors-flat').focus();
    await page.keyboard.press('Tab');
    await expect(tile(page, 'R-EMBER')).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog')).toContainText('Ember');
  });

  test('a building closure marks every room unavailable, not busy', async ({ page, signIn, as }) => {
    const fran = await as('fran');
    const { status } = await fran.json('POST', '/buildings/B-HQ/closures', { name: 'Fire drill', date: TODAY, start: '09:00', end: '10:00' });
    expect(status).toBe(201);
    await signIn('ada', floorsUrl({}));
    const tiles = page.getByTestId('floor-room');
    await expect(tiles).toHaveCount(5);
    for (const status of await tiles.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.status))) expect(status).toBe('closed');
    await expect(tile(page, 'R-ATLAS')).toHaveAttribute('aria-disabled', 'true');
  });

  test('a slot already in the past is unavailable', async ({ page, signIn }) => {
    await signIn('ada', floorsUrl({ start: '07:00', end: '08:00' }));
    await expect(tile(page, 'R-ATLAS')).toHaveAttribute('data-status', 'closed');
    await expect(tile(page, 'R-ATLAS')).toHaveAccessibleName(/Atlas 4 seats, /);
  });

  test('changing the building in the form shows that building\'s floors', async ({ page, signIn }) => {
    await signIn('ada', floorsUrl({}));
    await page.getByTestId('floors-building').selectOption('B-NORTH');
    await page.getByTestId('floors-submit').click();
    await expect(page).toHaveURL(/buildingId=B-NORTH/);
    // The address changes before the new building's floors arrive: retry until they do (failed once on Windows CI).
    await expect.poll(() => page.getByTestId('floor').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.floor))).toEqual(['4', '1']);
    await expect(page.getByTestId('floor-room')).toHaveText([/Aurora boardroom/, /Fjord/]);
  });

  test('flat view removes the 3D transform and is remembered after a reload', async ({ page, signIn }) => {
    await signIn('ada', floorsUrl({}));
    const stack = page.locator('.floors-stack');
    await expect(stack).not.toHaveCSS('transform', 'none');
    await page.getByTestId('floors-flat').check();
    await expect(page.getByTestId('floors-scene')).toHaveClass(/\bflat\b/);
    await expect(stack).toHaveCSS('transform', 'none');
    await page.reload();
    await expect(page.getByTestId('floors-flat')).toBeChecked();
    await expect(page.locator('.floors-stack')).toHaveCSS('transform', 'none');
  });

  test('reduced motion and small screens get the flat layout without opting in', async ({ page, signIn }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await signIn('ada', floorsUrl({}));
    await expect(page.locator('.floors-stack')).toHaveCSS('transform', 'none');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.setViewportSize({ width: 375, height: 800 });
    await expect(page.locator('.floors-stack')).toHaveCSS('transform', 'none');
    await expect(page.getByTestId('floors-flat')).not.toBeChecked();
  });
});
