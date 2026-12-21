// Take the screenshots for ../TOUR.md from a real app run, so they can be redone after any UI change.
// Starts its own app (demo data, clock frozen at Monday 2027-01-04 09:30, test API on, scheduler off) in a temporary
// DATA_DIR, signs in as each tour role through the test API, and writes docs/tour/<NN>-<name>.png.
// Exits 1 if any step fails, so a tour that no longer matches the app cannot pass unnoticed.
// Usage (from e2e/): npm run tour-screenshots
import { chromium, expect } from '@playwright/test';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import path from 'node:path';

const APP = path.resolve(import.meta.dirname, '..', '..');
const OUT = path.join(APP, 'docs', 'tour');
const DAY = '2027-01-05'; // the demo profile books "the next weekday": Tuesday
const venv = path.resolve(APP, '..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const python = process.env.PYTHON || (existsSync(venv) ? venv : process.platform === 'win32' ? 'python' : 'python3');

const port = await new Promise((resolve, reject) => {
  const s = createServer().once('error', reject);
  s.listen(0, '127.0.0.1', () => { const { port: p } = s.address(); s.close(() => resolve(p)); });
});
const dataDir = mkdtempSync(path.join(tmpdir(), 'rb-tour-'));
const env = { ...process.env, DATA_DIR: dataDir, HOST: '127.0.0.1', PORT: String(port), ENABLE_TEST_API: '1',
  APP_NOW: '2027-01-04T09:30', RUN_SCHEDULER: '0', LOG_REQUESTS: '0', PYTHONDONTWRITEBYTECODE: '1' };
const reset = spawnSync(python, ['run.py', '--reset', '--profile', 'demo'], { cwd: APP, env, encoding: 'utf-8' });
if (reset.status !== 0) { console.error(reset.stderr || reset.stdout); process.exit(1); }
const server = spawn(python, ['run.py'], { cwd: APP, env, stdio: 'ignore' });
const base = `http://127.0.0.1:${port}`;

const shots = [];
let failed = false;
const browser = await chromium.launch();
try {
  for (let i = 0; i < 100; i += 1) {
    try { if ((await fetch(`${base}/api/v1/health`)).ok) break; } catch { /* starting */ }
    await new Promise((r) => setTimeout(r, 100));
  }
  mkdirSync(OUT, { recursive: true });
  for (const old of readdirSync(OUT).filter((f) => f.endsWith('.png'))) rmSync(path.join(OUT, old));

  const as = async (username) => {
    const context = await browser.newContext({ baseURL: base, viewport: { width: 1280, height: 800 }, locale: 'en-GB', timezoneId: 'Europe/Berlin' });
    const page = await context.newPage();
    if (username) expect((await page.request.post('/api/v1/test/session', { data: { username } })).status()).toBe(200);
    return page;
  };
  const shot = async (page, name) => {
    const file = `${String(shots.length + 1).padStart(2, '0')}-${name}.png`;
    await page.screenshot({ path: path.join(OUT, file) });
    shots.push(file);
  };

  const anon = await as(null);
  await anon.goto('/');
  await expect(anon.getByLabel(/user ?name/i)).toBeVisible();
  await shot(anon, 'sign-in');

  const ada = await as('ada');
  await ada.goto('/#/find');
  await ada.getByTestId('search-date').fill('05/01/2027');    // VIEW-15: date fields take DD/MM/YYYY
  await ada.getByTestId('search-start').selectOption('10:00');
  await ada.getByTestId('search-end').selectOption('11:00');
  await ada.getByTestId('search-submit').click();
  // Wait for Tuesday's answer, not the first search the page runs for today: Ada's pairing session holds Atlas.
  await expect(ada.locator('[data-testid="room-row"][data-room-id="R-ATLAS"]').getByTestId('room-status')).not.toHaveText('Free');
  await shot(ada, 'find-a-room');

  await ada.locator('[data-testid="room-row"][data-room-id="R-DUNE"]').getByTestId('book-room').click();
  await ada.getByTestId('book-meeting-title').fill('Too many people');
  await ada.getByTestId('book-attendees').fill('3');
  await ada.getByTestId('book-dialog-submit').click();
  await expect(ada.getByTestId('book-dialog-error')).toContainText(/\S/);
  await shot(ada, 'booking-refused');
  await ada.getByTestId('book-dialog-close').click();

  await ada.goto('/#/bookings');
  await expect(ada.getByTestId('booking-row').first()).toBeVisible();
  await shot(ada, 'my-bookings');

  await ada.goto(`/#/floors?buildingId=B-HQ&date=${DAY}&start=09:30&end=10:30`);
  await expect(ada.getByTestId('floor-room').first()).toBeVisible();
  await ada.waitForTimeout(800); // let the 3D transition settle so the picture is sharp
  await shot(ada, 'floor-view');

  await ada.goto('/#/help');
  await expect(ada.getByText('Can Cy book for me?')).toBeVisible();
  await shot(ada, 'help-and-support');

  const fran = await as('fran');
  await fran.goto(`/#/all?from=${DAY}&to=2027-01-08`);
  await expect(fran.getByTestId('all-show-removed')).toBeVisible();
  await shot(fran, 'all-bookings');

  await fran.goto('/#/approvals');
  await expect(fran.getByText('Board preparation')).toBeVisible();
  await shot(fran, 'approvals');

  await fran.goto('/#/support');
  await expect(fran.getByText('Ember projector shows no picture')).toBeVisible();
  await shot(fran, 'support-inbox');

  // A few real changes through the API, so the audit log has something to show: Fran approves the boardroom booking
  // and answers Bo's support request, and Ada cancels her 1:1.
  const api = async (username) => {
    const { apiToken } = await (await fetch(`${base}/api/v1/test/session`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username }) })).json();
    return async (method, url, body, headers = {}) => {
      const res = await fetch(`${base}/api/v1${url}`, { method, headers: { Authorization: `Bearer ${apiToken}`, 'Content-Type': 'application/json', ...headers },
        body: body === undefined ? undefined : JSON.stringify(body) });
      if (!res.ok) throw new Error(`${method} ${url}: ${res.status} ${await res.text()}`);
      return res.json();
    };
  };
  const franApi = await api('fran');
  const pending = (await franApi('GET', '/bookings?status=pending')).bookings.find((b) => b.title === 'Board preparation');
  await franApi('POST', `/bookings/${pending.id}/approve`);
  await franApi('POST', '/support/requests/SR-DEMO1/messages', { message: 'A technician will check the Ember projector this afternoon.' });
  const adaApi = await api('ada');
  const oneToOne = (await adaApi('GET', `/bookings?from=${DAY}&to=${DAY}`)).bookings.find((b) => b.title === '1:1 with manager');
  await adaApi('POST', `/bookings/${oneToOne.id}/cancel`, { reason: 'Manager is travelling' }, { 'If-Match': `"${oneToOne.version}"` });

  const aud = await as('aud');
  await aud.goto('/#/audit');
  await expect(aud.getByText('BOOKING_CANCELLED').first()).toBeVisible();
  await shot(aud, 'audit-log');
} catch (error) {
  failed = true;
  console.error(`Tour screenshots stopped after ${shots.length} of 10: ${error.message}`);
} finally {
  await browser.close();
  server.kill();
  await new Promise((r) => server.once('exit', r).once('error', r) && setTimeout(r, 3000));
  rmSync(dataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
for (const s of shots) console.log(`docs/tour/${s}`);
process.exit(failed ? 1 : 0);
