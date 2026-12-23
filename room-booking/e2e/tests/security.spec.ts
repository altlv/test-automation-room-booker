import { request as playwrightRequest } from '@playwright/test';
import { expect, settled, test, TODAY } from '../support/fixtures.ts';

// OWASP in the browser. tests/test_owasp.py checks the server's headers and rules; these check that a real browser
// actually enforces them: the CSP stops injected script, the page can't be framed, the session cookie can't be read
// or sent cross-site (SEC-A01 CSRF, SEC-A03 injection, SEC-A05 misconfiguration, SEC-A07 sessions), sign-out ends the session on the server, and markup an admin stores is never run.
test.describe('browser security', { tag: '@security' }, () => {
  test('A05: the HTML page itself carries the CSP, nosniff, framing and referrer headers', async ({ page }) => {
    const response = await page.goto('/');
    const headers = response!.headers();
    expect(headers['content-security-policy']).toContain("script-src 'self'");
    expect(headers['content-security-policy']).toContain("frame-ancestors 'none'");
    expect(headers['x-content-type-options']).toBe('nosniff');
    expect(headers['x-frame-options']).toBe('DENY');
    expect(headers['referrer-policy']).toBe('same-origin');
  });

  test('A03: an injected inline script does not run and the browser reports a CSP violation', async ({ page, signIn }) => {
    await signIn('ada');
    const outcome = await page.evaluate(() => new Promise<{ ran: boolean; directive: string }>((resolve) => {
      document.addEventListener('securitypolicyviolation', (e) => resolve({ ran: Boolean((window as any).__ran), directive: e.effectiveDirective }), { once: true });
      const script = document.createElement('script');
      script.textContent = 'window.__ran = true';
      document.body.append(script);
    }));
    expect(outcome).toEqual({ ran: false, directive: 'script-src-elem' });
  });

  test('A05: an injected inline style is not applied, and the day and floor views still place everything', async ({ page, signIn }) => {
    const refused: string[] = [];
    page.on('console', (m) => { if (/content.security.policy/i.test(m.text())) refused.push(m.text()); });
    await signIn('ada', '#/schedule');
    // Widths come from the opening hours; without them every free area would collapse to nothing.
    await expect.poll(() => page.getByTestId('schedule-free').first().evaluate((e) => e.getBoundingClientRect().width)).toBeGreaterThan(50);
    await page.goto('/#/floors');
    await expect.poll(() => page.getByTestId('floor').evaluateAll((all) => all.map((e) => getComputedStyle(e).getPropertyValue('--level').trim())))
      .toEqual(['2', '1', '0']);
    expect(refused).toEqual([]);

    const position = await page.evaluate(() => {
      document.body.insertAdjacentHTML('beforeend', '<p id="cover" style="position:fixed;inset:0">Sign in again</p>');
      return getComputedStyle(document.getElementById('cover')!).position;
    });
    expect(position).toBe('static');
  });

  test('A03: an injected inline event handler does not run', async ({ page, signIn }) => {
    await signIn('ada');
    const ran = await page.evaluate(async () => {
      const button = document.createElement('button');
      button.setAttribute('onclick', 'window.__clicked = true');
      document.body.append(button);
      button.click();
      await new Promise((r) => setTimeout(r, 50));
      return Boolean((window as any).__clicked);
    });
    expect(ran).toBe(false);
  });

  test('A03: a script from another origin is refused', async ({ page, signIn }) => {
    await signIn('ada');
    const directive = await page.evaluate(() => new Promise<string>((resolve) => {
      document.addEventListener('securitypolicyviolation', (e) => resolve(e.effectiveDirective), { once: true });
      const script = document.createElement('script');
      script.src = 'https://attacker.invalid/steal.js';
      document.body.append(script);
    }));
    expect(directive).toBe('script-src-elem');
  });

  test('A05 clickjacking: another page cannot frame the app', async ({ page, baseURL }) => {
    // Browser-neutral: each engine shows a blocked frame differently (Chromium an error page, WebKit an empty frame),
    // so wait for the frame to finish loading, then check that none of the app's own page is in it. Unframed, the
    // app shows its sign-in form within a second (the planted defect framing-allowed proves the check can fail).
    await page.setContent('<!doctype html><title>attacker</title>');
    await page.evaluate((src) => new Promise<void>((resolve) => {
      const frame = document.createElement('iframe');
      Object.assign(frame, { id: 'victim', width: 800, height: 600, onload: () => setTimeout(resolve, 1500) });
      frame.src = src;
      document.body.append(frame);
      setTimeout(resolve, 8000);
    }), `${baseURL}/`);
    // Firefox's error page cannot be looked into at all; a frame that cannot be read is not the app.
    const frames = page.frames().filter((f) => f !== page.mainFrame());
    expect(frames).toHaveLength(1);
    const showsApp = await Promise.race([
      frames[0].evaluate(() => Boolean(document.querySelector('[data-testid="signin-form"], [data-testid="nav"], [data-testid="language"]'))).catch(() => false),
      new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 3000)),   // Firefox never answers for its error page
    ]);
    expect(showsApp, 'the framed page shows the app').toBe(false);
  });

  test('A07: the session cookie is HttpOnly and SameSite, and no token is kept in page storage', async ({ page, signIn, context }) => {
    await signIn('ada');
    const cookie = (await context.cookies()).find((c) => c.name === 'rb_session');
    expect(cookie).toMatchObject({ httpOnly: true, sameSite: 'Lax', path: '/' });
    // Secure is set only behind HTTPS (or X-Forwarded-Proto: https); this test runs on plain http://127.0.0.1.
    expect(cookie!.secure).toBe(false);
    const readable = await page.evaluate(() => ({ cookie: document.cookie, local: JSON.stringify(localStorage), session: JSON.stringify(sessionStorage) }));
    expect(readable.cookie).not.toContain('rb_session');
    expect(`${readable.local}${readable.session}`).not.toContain(cookie!.value);
  });

  test('A07: signing out ends the session on the server, so a copied cookie is useless', async ({ page, signIn, context, baseURL }) => {
    await signIn('ada');
    const stolen = (await context.cookies()).find((c) => c.name === 'rb_session')!.value;
    await page.getByTestId('sign-out').click();
    await expect(page.getByTestId('signin-form')).toBeVisible();
    const attacker = await playwrightRequest.newContext({ baseURL, extraHTTPHeaders: { Cookie: `rb_session=${stolen}` } });
    const res = await attacker.get('/api/v1/auth/me');
    expect(res.status()).toBe(401);
    await attacker.dispose();
  });

  test('A01 CSRF: a same-origin write without the CSRF token is refused and stores nothing', async ({ page, signIn, as }) => {
    await signIn('ada');
    const result = await page.evaluate(async (body) => {
      const res = await fetch('/api/v1/bookings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      return { status: res.status, code: (await res.json()).error?.code };
    }, { roomId: 'R-CEDAR', date: TODAY, start: '09:00', end: '10:00', title: 'No token', attendeeCount: 2, attendees: [], private: false });
    expect(result).toEqual({ status: 403, code: 'CSRF_TOKEN_INVALID' });
    expect(await (await as('fran')).list({ from: TODAY })).toEqual([]);
  });

  test('A01 CSRF: a form posted from another site books nothing', async ({ page, signIn, as, baseURL }) => {
    await signIn('ada');
    await page.setContent(`<form id="f" method="POST" action="${baseURL}/api/v1/bookings" enctype="text/plain">
      <input name='{"roomId":"R-CEDAR","date":"${TODAY}","start":"09:00","end":"10:00","title":"x","attendeeCount":1,"attendees":[],"private":false,"pad":"' value='"}'></form>`);
    const response = page.waitForResponse((r) => r.url().endsWith('/api/v1/bookings'));
    await page.locator('#f').evaluate((form: HTMLFormElement) => form.submit());
    expect((await response).status()).toBeGreaterThanOrEqual(400);
    expect(await (await as('fran')).list({ from: TODAY })).toEqual([]);
  });

  test('A03 stored XSS: markup an admin saves in a room name is shown as text on every attendee page', async ({ page, signIn, as }) => {
    const name = '<img src=x onerror=__pwned=1>Cedar';
    const fran = await as('fran');
    const patched = await fran.json('PATCH', '/rooms/R-CEDAR', { name });
    expect(patched.status, JSON.stringify(patched.body)).toBe(200);
    await (await as('bo')).book({ roomId: 'R-CEDAR', title: 'Seen by ada' });
    const violations: string[] = [];
    page.on('console', (m) => { if (m.type() === 'error') violations.push(m.text()); });
    await signIn('ada', `#/floors?buildingId=B-HQ&date=${TODAY}&start=11:00&end=12:00`);
    await expect(page.locator('[data-room-id="R-CEDAR"] .room-name')).toHaveText(name);
    for (const hash of [`#/find`, `#/schedule?building=B-HQ&date=${TODAY}`, `#/week?room=R-CEDAR&date=${TODAY}`]) {
      await page.goto(`/${hash}`);
      await expect(page.locator('main h2').first()).toBeVisible();
      await settled(page);
      await expect(page.locator('main img'), hash).toHaveCount(0);
    }
    await settled(page);
    // Absence check: wait until the page has settled, then read once (retrying an absence passes at once).
    // eslint-disable-next-line no-restricted-syntax
    expect(await page.evaluate(() => (window as any).__pwned)).toBeUndefined();
  });

  test('A01: an attendee opening an admin route by URL gets no admin data, and the API refuses them', async ({ page, signIn, as }) => {
    const calls: { url: string; status: number }[] = [];
    page.on('response', (r) => { if (r.url().includes('/api/v1/')) calls.push({ url: r.url(), status: r.status() }); });
    await signIn('ada', '#/admin');
    await expect(page.locator('main h2').first()).toBeVisible();
    // /users/directory is the colleague list every page loads for the organiser and invitee pickers; nothing else
    // under /users, /audit or /reports may be requested for an attendee.
    expect(calls.filter((c) => /\/(users|audit|reports)/.test(c.url) && !c.url.endsWith('/users/directory'))).toEqual([]);
    const ada = await as('ada');
    for (const url of ['/users', '/audit']) expect((await ada.json('GET', url)).status, url).toBe(403);
    const { body } = await ada.json('GET', '/users/directory');
    for (const entry of body.users ?? body) expect(Object.keys(entry).sort(), 'API3: the directory exposes no role, email or status').toEqual(['displayName', 'id', 'username']);
  });
});
