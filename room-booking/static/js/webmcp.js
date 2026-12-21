// WebMCP (AGENT-01..05): the page registers its own actions as tools that an AI agent in the browser, or a test, can
// call. The tools act as the signed-in user, through the same API calls as the buttons, so every server rule (roles,
// CSRF, conflicts, approval, versions) still applies. Nothing is registered when the browser has no WebMCP
// (navigator.modelContext or document.modelContext); the app works the same without it.
//
// Spec: https://webmachinelearning.github.io/webmcp/ (W3C community draft). The browser does not validate arguments
// against inputSchema, so execute() validates them here. Tools are unregistered by aborting the signal on sign-out.
import { api, can, confirmDialog, formatDay, newKey, state, t } from './core.js';

const TIME = '^([01][0-9]|2[0-3]):[0-5][0-9]$';
const DATE = '^[0-9]{4}-[0-9]{2}-[0-9]{2}$';
const REMOVED = ['cancelled', 'released', 'rejected'];
let controller = null;

export const modelContext = () => navigator.modelContext || document.modelContext || null;
export const registeredTools = [];

/** Minimal JSON Schema check for the shapes used below: required, type, enum, pattern, minimum, maximum, items. */
export function validate(schema, input) {
  const problems = [];
  const value = input ?? {};
  if (typeof value !== 'object' || Array.isArray(value)) return ['arguments must be an object'];
  for (const name of schema.required || []) if (value[name] === undefined) problems.push(`${name} is required`);
  for (const [name, v] of Object.entries(value)) {
    const rule = schema.properties[name];
    if (!rule) { problems.push(`${name} is not a known argument`); continue; }
    const type = Array.isArray(v) ? 'array' : Number.isInteger(v) ? 'integer' : typeof v;
    const fits = rule.type === type || (rule.type === 'number' && type === 'integer');
    if (!fits) { problems.push(`${name} must be ${rule.type}`); continue; }
    if (rule.enum && !rule.enum.includes(v)) problems.push(`${name} must be one of ${rule.enum.join(', ')}`);
    if (rule.pattern && !new RegExp(rule.pattern).test(v)) problems.push(`${name} has the wrong format`);
    if (rule.minimum !== undefined && v < rule.minimum) problems.push(`${name} must be at least ${rule.minimum}`);
    if (rule.maximum !== undefined && v > rule.maximum) problems.push(`${name} must be at most ${rule.maximum}`);
    if (rule.maxLength !== undefined && v.length > rule.maxLength) problems.push(`${name} is too long`);
    if (rule.items?.enum) for (const item of v) if (!rule.items.enum.includes(item)) problems.push(`${name}: ${item} is not allowed`);
  }
  return problems;
}

const text = (data) => ({ content: [{ type: 'text', text: JSON.stringify(data) }] });
const failure = (message, code = 'INVALID_ARGUMENTS') => ({ isError: true, content: [{ type: 'text', text: JSON.stringify({ error: { code, message } }) }] });

/** Wrap a handler: validate, call, and turn API errors into tool errors the agent can read. */
function tool(definition, handler) {
  return {
    ...definition,
    async execute(input, client) {
      const problems = validate(definition.inputSchema, input);
      if (problems.length) return failure(problems.join('; '));
      try {
        return text(await handler(input ?? {}, client));
      } catch (error) {
        return failure(error.message, error.code || 'FAILED');
      }
    },
  };
}

function definitions() {
  const tools = [];
  const equipment = [...new Set(state.rooms.flatMap((r) => r.equipment))].sort();
  tools.push(tool({
    name: 'search_rooms',
    description: 'Find meeting rooms that are free for a time slot. Returns rooms with availability, capacity, equipment and booking policies.',
    inputSchema: {
      type: 'object',
      properties: {
        date: { type: 'string', pattern: DATE, description: 'Day, YYYY-MM-DD (office time zone of the building).' },
        start: { type: 'string', pattern: TIME, description: 'Start time HH:MM, a multiple of 15 minutes.' },
        end: { type: 'string', pattern: TIME, description: 'End time HH:MM, after start.' },
        minCapacity: { type: 'integer', minimum: 1, description: 'Seats needed.' },
        buildingId: { type: 'string', enum: state.buildings.map((b) => b.id), description: 'Limit to one building.' },
        equipment: { type: 'array', items: { type: 'string', enum: equipment }, description: 'Equipment that must be present.' },
      },
      required: ['date', 'start', 'end'],
    },
    annotations: { readOnlyHint: true },
  }, async ({ date, start, end, minCapacity, buildingId, equipment: needs }) => {
    const params = new URLSearchParams({ date, start, end });
    if (minCapacity) params.set('minCapacity', String(minCapacity));
    if (buildingId) params.set('buildingId', buildingId);
    if (needs?.length) params.set('equipment', needs.join(','));
    const { data } = await api('GET', `/rooms?${params}`);
    return { rooms: data.rooms.map((r) => ({ id: r.id, name: r.name, building: r.buildingName, floor: r.floor, capacity: r.capacity,
      equipment: r.equipment, available: r.available, unavailableReason: r.unavailableReason ?? null, requiresApproval: r.policies.requiresApproval })),
    suggestions: data.suggestions || [] };
  }));

  tools.push(tool({
    name: 'list_my_bookings',
    description: 'List the signed-in user\'s bookings from today on. Removed bookings (cancelled, released, rejected) are left out unless includeRemoved is true.',
    inputSchema: { type: 'object', properties: { includeRemoved: { type: 'boolean', description: 'Also list removed bookings.' } } },
    annotations: { readOnlyHint: true },
  }, async ({ includeRemoved = false }) => {
    const params = new URLSearchParams({ mine: 'true', from: state.config.today, limit: '100' });
    if (!includeRemoved) params.set('status', 'pending,active,checked_in');
    const { data } = await api('GET', `/bookings?${params}`);
    return { bookings: data.bookings.map((b) => ({ id: b.id, room: b.roomName, date: b.date, start: b.start, end: b.end, title: b.title ?? null, status: b.status })) };
  }));

  if (can('write')) {
    tools.push(tool({
      name: 'book_room',
      description: 'Book a meeting room for the signed-in user. Sending the same requestKey again returns the first booking instead of booking twice. Large rooms may need approval: the result status is then "pending".',
      inputSchema: {
        type: 'object',
        properties: {
          roomId: { type: 'string', enum: state.rooms.map((r) => r.id), description: 'Room ID from search_rooms.' },
          date: { type: 'string', pattern: DATE },
          start: { type: 'string', pattern: TIME },
          end: { type: 'string', pattern: TIME },
          title: { type: 'string', maxLength: 120, description: 'Meeting title.' },
          attendeeCount: { type: 'integer', minimum: 1, description: 'People attending, at most the room capacity.' },
          requestKey: { type: 'string', maxLength: 128, description: 'Optional idempotency key; reuse it to retry safely.' },
        },
        required: ['roomId', 'date', 'start', 'end', 'title', 'attendeeCount'],
      },
    }, async ({ requestKey, ...booking }) => {
      const { data, status } = await api('POST', '/bookings', { ...booking, attendees: [], private: false, requestKey: requestKey || newKey() });
      document.dispatchEvent(new CustomEvent('bookings-changed'));
      return { id: data.id, status: data.status, room: data.roomName, date: data.date, start: data.start, end: data.end, replay: status === 200 };
    }));

    tools.push(tool({
      name: 'cancel_booking',
      description: 'Cancel one of the signed-in user\'s bookings. The user is asked to confirm in the page first; if they decline, nothing changes. Cancelled bookings are kept and shown as cancelled.',
      inputSchema: {
        type: 'object',
        properties: { bookingId: { type: 'string', maxLength: 64 }, reason: { type: 'string', maxLength: 200 } },
        required: ['bookingId'],
      },
      annotations: { destructiveHint: true },
    }, async ({ bookingId, reason }, client) => {
      const { data: booking } = await api('GET', `/bookings/${encodeURIComponent(bookingId)}`);
      const ask = () => confirmDialog(t('agent.confirmCancel', { title: booking.title || t('private'), when: `${formatDay(booking.date)} ${booking.start}–${booking.end}` }), t('cancel.confirm'), 'agent-confirm');
      // A person decides: through the agent's own user-interaction hook when it offers one, else the page dialog.
      const confirmed = client?.requestUserInteraction ? await client.requestUserInteraction(ask) : await ask();
      if (!confirmed) return { cancelled: false, reason: 'The user declined.' };
      const { data } = await api('POST', `/bookings/${encodeURIComponent(bookingId)}/cancel`, reason ? { reason } : {}, { 'If-Match': `"${booking.version}"` });
      document.dispatchEvent(new CustomEvent('bookings-changed'));
      return { cancelled: true, id: data.id, status: data.status };
    }));
  }

  tools.push(tool({
    name: 'open_floor_view',
    description: 'Show the 3D floor view of a building in the page, with each room coloured free or busy for a time slot.',
    inputSchema: {
      type: 'object',
      properties: {
        buildingId: { type: 'string', enum: state.buildings.map((b) => b.id) },
        date: { type: 'string', pattern: DATE }, start: { type: 'string', pattern: TIME }, end: { type: 'string', pattern: TIME },
      },
      required: ['buildingId'],
    },
    annotations: { readOnlyHint: true },
  }, async (args) => {
    location.hash = `#/floors?${new URLSearchParams(args)}`;
    return { opened: location.hash };
  }));

  if (can('read')) {
    tools.push(tool({
      name: 'show_removed_bookings',
      description: 'Facilitators only: on the All bookings page, show or hide removed bookings (cancelled, released, rejected).',
      inputSchema: { type: 'object', properties: { shown: { type: 'boolean' } }, required: ['shown'] },
      annotations: { readOnlyHint: true },
    }, async ({ shown }) => {
      const params = new URLSearchParams(location.hash.startsWith('#/all?') ? location.hash.slice(6) : '');
      params.delete('status');
      if (shown) params.set('removed', 'shown'); else params.delete('removed');
      location.hash = `#/all?${params}`;
      return { page: 'all bookings', removedShown: shown, removedStatuses: REMOVED };
    }));
  }
  return tools;
}

/** Register the signed-in user's tools. Called after sign-in and after a language change; replaces earlier ones. */
export function registerTools() {
  unregisterTools();
  const context = modelContext();
  if (!context?.registerTool || !state.user) return 0;
  controller = new AbortController();
  for (const definition of definitions()) {
    try {
      context.registerTool(definition, { signal: controller.signal });
      registeredTools.push(definition.name);
    } catch (error) {
      console.warn(`WebMCP: could not register ${definition.name}:`, error.message);
    }
  }
  document.documentElement.dataset.webmcp = registeredTools.join(' ');
  return registeredTools.length;
}

export function unregisterTools() {
  if (controller) controller.abort();
  controller = null;
  registeredTools.length = 0;
  delete document.documentElement.dataset.webmcp;
}
