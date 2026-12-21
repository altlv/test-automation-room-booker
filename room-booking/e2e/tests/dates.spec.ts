import { expect, test } from '../support/fixtures.ts';

// VIEW-15: every date field shows and accepts DD/MM/YYYY, whatever the browser's language, and the API still gets
// ISO dates. Found when the tour screenshots showed 01/05/2027 for Tuesday 5 January: the browser's own date
// picker followed the reader's locale (en-US here), so the same page read differently per reader.

const DATE_FIELDS: [string, string, string][] = [
  ['ada', '#/find', 'search-date'],
  ['ada', '#/find', 'ft-from'],
  ['ada', '#/schedule', 'schedule-date'],
  ['ada', '#/week', 'week-date'],
  ['ada', '#/floors', 'floors-date'],
  ['fran', '#/all', 'all-from'],
  ['fran', '#/reports', 'report-from'],
];

test.describe('VIEW-15: dates are shown day first', () => {
  test.use({ locale: 'en-US' });                         // a month-first browser: the app must not follow it

  for (const [who, route, testid] of DATE_FIELDS) {
    test(`${testid} on ${route} shows DD/MM/YYYY in a US-English browser`, async ({ page, signIn }) => {
      await signIn(who as 'ada' | 'fran', route);
      const field = page.getByTestId(testid);
      await expect(field).toHaveValue(/^\d{2}\/\d{2}\/\d{4}$/);
      await expect(field).toHaveAttribute('placeholder', 'DD/MM/YYYY');
    });
  }

  test('Find a room starts on today, written 04/01/2027, with the format in its label', async ({ page, signIn }) => {
    await signIn('ada', '#/find');                        // the fixture clock is Monday 4 January 2027, 08:00
    await expect(page.getByTestId('search-date')).toHaveValue('04/01/2027');
    await expect(page.getByLabel('Date (DD/MM/YYYY)', { exact: true })).toHaveValue('04/01/2027');
  });

  test('the booking dialog shows the chosen day as DD/MM/YYYY too', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('book-room').first().click();
    await expect(page.getByTestId('book-date')).toHaveValue('04/01/2027');
  });

  test('the German UI shows the same order, with a German hint', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('language').selectOption('de');
    await expect(page.locator('html')).toHaveAttribute('lang', 'de');
    await expect(page.getByTestId('search-date')).toHaveValue('04/01/2027');
    await expect(page.getByTestId('search-date')).toHaveAttribute('placeholder', 'TT/MM/JJJJ');
  });
});

test.describe('VIEW-15: dates typed as DD/MM/YYYY reach the API as ISO', () => {
  test('searching 05/01/2027 asks the server for 2027-01-05', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('05/01/2027');
    const request = page.waitForRequest((r) => r.url().includes('/api/v1/rooms?'));
    await page.getByTestId('search-submit').click();
    expect(new URL((await request).url()).searchParams.get('date')).toBe('2027-01-05');
    await expect(page.getByTestId('search-error')).toBeEmpty();
  });

  test('a booking made for 05/01/2027 is stored for Tuesday 2027-01-05, not 1 May', async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('book-room').first().click();
    await page.getByTestId('book-meeting-title').fill('Day-first check');
    await page.getByTestId('book-date').fill('05/01/2027');
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.locator('#dialog')).toBeHidden();
    await expect.poll(async () => (await (await as('ada')).list({ mine: 'true', from: '2027-01-04' }))
      .filter((b) => b.title === 'Day-first check').map((b) => b.date)).toEqual(['2027-01-05']);
  });

  test('typing a date in the day view and pressing Enter opens that day', async ({ page, signIn }) => {
    await signIn('ada', '#/schedule');
    await page.getByTestId('schedule-date').fill('06/01/2027');
    await page.getByTestId('schedule-date').press('Enter');
    await expect(page).toHaveURL(/#\/schedule\?.*date=2027-01-06/);
    await expect(page.getByTestId('schedule-date')).toHaveValue('06/01/2027');
  });
});

test.describe('VIEW-15: dates in another shape are refused before any request', () => {
  for (const [what, typed] of [
    ['month first', '01/13/2027'],
    ['no leading zeros', '5/1/2027'],
    ['a day that does not exist', '31/02/2027'],
    ['month 13', '05/13/2027'],
    ['empty', ''],
  ]) {
    test(`Find a room refuses ${what} (${typed || 'nothing'})`, async ({ page, signIn }) => {
      await signIn('ada', '#/find');
      await expect(page.getByTestId('book-room').first()).toBeVisible();   // the first search has run
      let sent = 0;
      page.on('request', (r) => { if (r.url().includes('/api/v1/rooms?')) sent += 1; });
      await page.getByTestId('search-date').fill(typed);
      await page.getByTestId('search-submit').click();
      await expect(page.getByTestId('search-error')).toHaveText('Enter the date as DD/MM/YYYY, for example 05/01/2027.');
      await expect(page.getByTestId('search-date')).toHaveAttribute('aria-invalid', '');
      await expect(page.getByTestId('search-date')).toBeFocused();
      expect(sent).toBe(0);
    });
  }

  test('a past day is refused with the first allowed day, written day first', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('01/01/2027');
    await page.getByTestId('search-submit').click();
    await expect(page.getByTestId('search-error')).toHaveText('Choose 04/01/2027 or later.');
  });

  test('the booking dialog refuses a month-first date and books nothing', async ({ page, signIn, as }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('book-room').first().click();
    await page.getByTestId('book-meeting-title').fill('Month-first check');
    await page.getByTestId('book-date').fill('01/13/2027');
    await page.getByTestId('book-dialog-submit').click();
    await expect(page.getByTestId('book-dialog-error')).toHaveText('Enter the date as DD/MM/YYYY, for example 05/01/2027.');
    await expect(page.locator('#dialog')).toBeVisible();
    expect((await (await as('ada')).list({ mine: 'true', from: '2027-01-04' })).filter((b) => b.title === 'Month-first check')).toEqual([]);
  });

  test('fixing the date clears the error and the field is valid again', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('5/1/2027');
    await page.getByTestId('search-submit').click();
    await expect(page.getByTestId('search-error')).not.toBeEmpty();
    await page.getByTestId('search-date').fill('05/01/2027');
    await page.getByTestId('search-submit').click();
    await expect(page.getByTestId('search-error')).toBeEmpty();
    await expect(page.getByTestId('search-date')).not.toHaveAttribute('aria-invalid', /.*/);
  });
});

test.describe('VIEW-15: date fields keep only what a date can hold', () => {
  test('typing 05012027 fills in the slashes', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    const field = page.getByTestId('search-date');
    await field.clear();
    await field.pressSequentially('05012027');
    await expect(field).toHaveValue('05/01/2027');
  });

  test('letters, spaces and symbols never reach the field', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    const field = page.getByTestId('search-date');
    await field.clear();
    await field.pressSequentially('0a5 -/x0.1/2027!');
    await expect(field).toHaveValue('05/01/2027');
  });

  test('pasted script text is reduced to digits and slashes and is refused, not run', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    let dialogs = 0;
    page.on('dialog', async (d) => { dialogs += 1; await d.dismiss(); });
    const field = page.getByTestId('search-date');
    await field.fill('<img src=x onerror=alert(1)>');
    await expect(field).toHaveValue('1');
    await page.getByTestId('search-submit').click();
    await expect(page.getByTestId('search-error')).toHaveText('Enter the date as DD/MM/YYYY, for example 05/01/2027.');
    await expect(page.locator('img[src="x"]')).toHaveCount(0);
    expect(dialogs).toBe(0);
  });

  test('a pasted ISO date is turned round, because it cannot be misread', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('2027-01-05');
    await expect(page.getByTestId('search-date')).toHaveValue('05/01/2027');
    const request = page.waitForRequest((r) => r.url().includes('/api/v1/rooms?'));
    await page.getByTestId('search-submit').click();
    expect(new URL((await request).url()).searchParams.get('date')).toBe('2027-01-05');
  });

  test('a date pasted with words and spaces around it is kept whole', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('  Date: 05/01/2027  ');
    await expect(page.getByTestId('search-date')).toHaveValue('05/01/2027');
  });

  test('no more than DD/MM/YYYY fits: extra digits are dropped', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    await page.getByTestId('search-date').fill('05/01/202799');
    await expect(page.getByTestId('search-date')).toHaveValue('05/01/2027');
  });

  test('Backspace can delete a slash it filled in, and typing goes on from there', async ({ page, signIn }) => {
    await signIn('ada', '#/find');
    const field = page.getByTestId('search-date');
    await field.clear();
    await field.pressSequentially('050');
    await expect(field).toHaveValue('05/0');
    await field.press('Backspace');
    await field.press('Backspace');
    await expect(field).toHaveValue('05');
    await field.pressSequentially('012027');
    await expect(field).toHaveValue('05/01/2027');
  });
});
