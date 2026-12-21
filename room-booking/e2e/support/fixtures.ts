import { test as base, expect, request as playwrightRequest, type APIRequestContext, type Page } from '@playwright/test';
import path from 'node:path';
import { AppServer, TODAY } from './app-server.ts';

export { expect };
export { TODAY };

/** TEST-10: wait until the page has no API call or translation load in flight (instead of networkidle or a sleep). */
export async function settled(page: Page) {
  await expect(page.locator('html')).toHaveAttribute('data-pending-requests', '0');
}

export type Username = 'ada' | 'bo' | 'cy' | 'fran' | 'aud';
export type Booking = { id: string; status: string; version: number; roomId: string; title?: string; date: string; start: string; end: string;
  organizer?: { username?: string; id?: string } | string; [key: string]: unknown };

/** A seeded user talking to the API directly with a Bearer token: the "server truth" side of every check. */
export class ApiUser {
  constructor(readonly username: Username, readonly context: APIRequestContext) {}

  async json(method: 'GET' | 'POST' | 'PATCH' | 'DELETE', url: string, data?: unknown, headers: Record<string, string> = {}) {
    const res = await this.context.fetch(`/api/v1${url}`, { method, data, headers });
    const body = res.headers()['content-type']?.includes('json') ? await res.json() : await res.text();
    return { status: res.status(), body };
  }

  async book(overrides: Partial<Record<string, unknown>> = {}): Promise<Booking> {
    const { status, body } = await this.json('POST', '/bookings', {
      roomId: 'R-CEDAR', title: `${this.username} setup`, attendeeCount: 2, date: TODAY, start: '09:00', end: '10:00',
      attendees: [], private: false, requestKey: `setup-${this.username}-${JSON.stringify(overrides)}`, ...overrides });
    expect(status, JSON.stringify(body)).toBe(201);
    return body as Booking;
  }

  async get(id: string): Promise<Booking> {
    const { status, body } = await this.json('GET', `/bookings/${id}`);
    expect(status, JSON.stringify(body)).toBe(200);
    return body as Booking;
  }

  async cancel(id: string) {
    const booking = await this.get(id);
    const { status, body } = await this.json('POST', `/bookings/${id}/cancel`, {}, { 'If-Match': `"${booking.version}"` });
    expect(status, JSON.stringify(body)).toBe(200);
    return body as Booking;
  }

  async list(params: Record<string, string>): Promise<Booking[]> {
    const { status, body } = await this.json('GET', `/bookings?${new URLSearchParams(params)}`);
    expect(status, JSON.stringify(body)).toBe(200);
    return (body as { bookings: Booking[] }).bookings;
  }
}

export type ToolResult = { isError: boolean; data: any; raw: any };

/** The test's handle on the WebMCP host injected by agent-polyfill.js. */
export class Agent {
  constructor(private page: Page) {}
  names(): Promise<string[]> { return this.page.evaluate(() => (window as any).__agent.names()); }
  definition(name: string): Promise<any> { return this.page.evaluate((n) => (window as any).__agent.definition(n), name); }
  definitions(): Promise<any[]> { return this.page.evaluate(() => (window as any).__agent.definitions()); }
  log(): Promise<{ registered: string[]; removed: string[]; duplicates: string[]; interactions: number }> {
    return this.page.evaluate(() => (window as any).__agent.log());
  }
  keep(name: string): Promise<boolean> { return this.page.evaluate((n) => (window as any).__agent.keep(n), name); }
  async callKept(name: string, args: unknown): Promise<ToolResult> {
    const raw = await this.page.evaluate(([n, a]) => (window as any).__agent.callKept(n, a), [name, args] as const);
    return { isError: raw.isError === true, data: JSON.parse(raw.content[0].text), raw };
  }
  /** Returns a promise; do not await it before answering a confirm dialog the tool opens. */
  async call(name: string, args: unknown, withInteraction = true): Promise<ToolResult> {
    const raw = await this.page.evaluate(([n, a, w]) => (window as any).__agent.call(n, a, w), [name, args, withInteraction] as const);
    expect(Array.isArray(raw?.content), `tool result must have a content array: ${JSON.stringify(raw)}`).toBe(true);
    expect(raw.content[0].type).toBe('text');
    return { isError: raw.isError === true, data: JSON.parse(raw.content[0].text), raw };
  }
}

type Options = { profile: 'empty' | 'demo' | 'busy-week' | 'edge-cases' };

type Fixtures = {
  app: AppServer;
  as: (username: Username) => Promise<ApiUser>;
  signIn: (username: Username, hash?: string) => Promise<void>;
  agent: Agent;
};

export const test = base.extend<Fixtures & Options>({
  /** Seed profile loaded by run.py --reset; tests that need a populated app use test.use({ profile: 'demo' }). */
  profile: ['empty', { option: true }],
  app: async ({ profile }, use, testInfo) => {
    const app = new AppServer();
    await app.start(profile);
    await use(app);
    await app.stop();
    if (testInfo.status !== testInfo.expectedStatus) await testInfo.attach('app.log', { body: app.log, contentType: 'text/plain' });
  },
  baseURL: async ({ app }, use) => { await use(app.baseURL); },
  as: async ({ app }, use) => {
    const contexts: APIRequestContext[] = [];
    await use(async (username) => {
      const anon = await playwrightRequest.newContext({ baseURL: app.baseURL });
      const res = await anon.post('/api/v1/test/session', { data: { username } });
      expect(res.status()).toBe(200);
      const { apiToken } = await res.json();
      await anon.dispose();
      const context = await playwrightRequest.newContext({ baseURL: app.baseURL, extraHTTPHeaders: { Authorization: `Bearer ${apiToken}` } });
      contexts.push(context);
      return new ApiUser(username, context);
    });
    for (const c of contexts) await c.dispose();
  },
  signIn: async ({ page }, use) => {
    await use(async (username, hash = '#/find') => {
      // The test API signs in without a password and sets the same session cookie as the sign-in form.
      const res = await page.request.post('/api/v1/test/session', { data: { username } });
      expect(res.status()).toBe(200);
      await page.goto(`/${hash}`);
      await expect(page.getByTestId('current-user')).toContainText(/\S/);
    });
  },
  agent: async ({ page }, use) => {
    await page.addInitScript({ path: path.join(import.meta.dirname, 'agent-polyfill.js') });
    await use(new Agent(page));
  },
});
