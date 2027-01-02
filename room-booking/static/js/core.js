// Shared UI plumbing: API calls, translations, formatting and an accessible form dialog.
// Every state the UI shows comes from an API response; nothing is assumed to succeed.

export const state = { user: null, csrf: null, config: null, rooms: [], buildings: [], directory: [], lang: 'en', strings: {}, fallback: {} };

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
// Sets innerHTML and then the positions written as data-style="left:10%". The security policy refuses style="..." in
// markup, so an injected style does nothing (E-23); styles set from script are allowed.
export function renderStyled(element, html) {
  element.innerHTML = html;
  element.querySelectorAll('[data-style]').forEach((e) => { e.style.cssText = e.dataset.style; });
}

export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// TEST-10: <html data-pending-requests="N"> counts requests in flight (API calls and translation files), so tests
// can wait for "0" instead of guessing when the page has finished loading.
let pendingRequests = 0;
const setPending = (delta) => { pendingRequests += delta; document.documentElement.dataset.pendingRequests = String(pendingRequests); };
setPending(0);
async function tracked(work) {
  setPending(1);
  try { return await work(); } finally { setPending(-1); }
}

// ---------- translations (NFR-11) ----------
export async function loadLanguage(lang) {
  const get = (code) => tracked(async () => (await fetch(`/static/i18n/${code}.json`)).json());
  state.fallback = await get('en');
  state.strings = lang === 'en' ? state.fallback : await get(lang);
  state.lang = lang;
  document.documentElement.lang = lang;
  localStorage.setItem('lang', lang);
  $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
}

export function t(key, params = {}) {
  const text = state.strings[key] ?? state.fallback[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => (params[name] ?? `{${name}}`));
}

// ---------- API ----------
export class ApiError extends Error {
  constructor(status, body) {
    const error = body && body.error;
    super((error && error.message) || `Request failed (${status})`);
    Object.assign(this, { status, code: error && error.code, details: (error && error.details) || [], requestId: error && error.requestId });
  }
}

export function api(method, path, body, extraHeaders = {}) {
  return tracked(() => request(method, path, body, extraHeaders));
}

async function request(method, path, body, extraHeaders) {
  const headers = { ...extraHeaders };
  const options = { method, headers, credentials: 'same-origin' };
  if (body !== undefined) { headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
  if (method !== 'GET' && state.csrf) headers['X-CSRF-Token'] = state.csrf;
  const response = await fetch(path.startsWith('/api/') || path.startsWith('/sessions') || path.startsWith('/reservations') ? path : `/api/v1${path}`, options);
  let data = null;
  const type = response.headers.get('content-type') || '';
  if (type.includes('json')) { try { data = await response.json(); } catch { data = null; } } else { data = await response.text(); }
  // AUTH-10: the server marks every answer with what this person may do now. Another mark than the last one: it changed.
  const access = response.headers.get('X-Access');
  if (access && access !== state.access) {
    const known = state.access;
    state.access = access;
    if (known && !path.startsWith('/auth/')) document.dispatchEvent(new CustomEvent('access-changed'));
  }
  if (response.status === 401 && !path.startsWith('/auth/login')) document.dispatchEvent(new CustomEvent('signed-out'));
  if (!response.ok) throw new ApiError(response.status, data);
  return { status: response.status, data, headers: response.headers };
}

// ---------- formatting ----------
export const toMinutes = (hhmm) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3));
export const toTime = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
export function addDays(iso, days) { const d = new Date(`${iso}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); }
export function weekday(iso) { return new Date(`${iso}T12:00:00Z`).getUTCDay(); }
export function formatDay(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(state.lang === 'de' ? 'de-DE' : 'en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' });
}
// ---------- VIEW-15: date fields show and accept DD/MM/YYYY ----------
// A plain text field, not <input type=date>: the browser's own picker shows its locale's order (01/05/2027 for
// 5 January in en-US), so the same page read differently per reader. The API still speaks ISO (YYYY-MM-DD).
export function toDisplayDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '';
}
/** ROOM-10: the dates a room can be booked, e.g. "From 01/02/2027 to 30/06/2027"; '' when it has none. */
export function roomDates(room) {
  const key = room.activeFrom ? (room.activeTo ? 'room.fromTo' : 'room.from') : room.activeTo ? 'room.to' : '';
  return key && t(key, { from: toDisplayDate(room.activeFrom), to: toDisplayDate(room.activeTo) });
}
/** ROOM-11: from when a room cannot be booked, e.g. "Not available for booking from 05/01/2027 12:00"; '' when it can. */
export function offLimitsText(room) {
  return room.offLimitsFrom ? t('room.offFrom', { when: `${toDisplayDate(room.offLimitsFrom.slice(0, 10))} ${room.offLimitsFrom.slice(11)}` }) : '';
}
/** DD/MM/YYYY → ISO, or null when it is not a real calendar date in that shape. */
export function parseDisplayDate(text) {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(String(text ?? '').trim());
  if (!m) return null;
  const iso = `${m[3]}-${m[2]}-${m[1]}`;
  const d = new Date(`${iso}T12:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === iso ? iso : null;
}
/**
 * Cleans what is typed or pasted into a date field: only digits and '/' are kept, at most DD/MM/YYYY worth, and a
 * slash is put in when a part is full ("05012027" → "05/01/2027"). A pasted ISO date ("2027-01-05") is turned round,
 * since it cannot be misread. Anything else stays for readDate() to refuse with a message, never silently guessed.
 */
export function cleanDateText(raw) {
  const text = String(raw ?? '');
  const iso = /^\s*(\d{4})-(\d{2})-(\d{2})\s*$/.exec(text);
  if (iso) return `${iso[3]}/${iso[2]}/${iso[1]}`;
  const max = [2, 2, 4];
  let out = '';
  let part = 0;
  let len = 0;
  for (const ch of text) {
    if (ch === '/') {
      if (len > 0 && part < 2) { out += '/'; part += 1; len = 0; }
      continue;
    }
    if (ch < '0' || ch > '9') continue;
    if (len === max[part]) {
      if (part === 2) break;
      out += '/'; part += 1; len = 0;
    }
    out += ch; len += 1;
  }
  return out;
}
document.addEventListener('input', (event) => {
  const el = event.target;
  if (!(el instanceof HTMLInputElement) || !el.hasAttribute('data-date-field')) return;
  const cleaned = cleanDateText(el.value);
  if (cleaned !== el.value) { el.value = cleaned; el.setSelectionRange(cleaned.length, cleaned.length); }
  el.removeAttribute('aria-invalid');
});
export function dateLabel(key) {
  return `<span>${esc(t(key))} <span class="hint">(${esc(t('date.placeholder'))})</span></span>`;
}
export function dateInput({ name = '', id = '', value = '', testid, min = '', required = false, extra = '' }) {
  return `<input type="text" inputmode="numeric" autocomplete="off" data-date-field
    placeholder="${esc(t('date.placeholder'))}" value="${esc(toDisplayDate(value))}"
    ${name ? `name="${esc(name)}"` : ''} ${id ? `id="${esc(id)}"` : ''} ${min ? `data-min="${esc(min)}"` : ''}
    ${required ? 'required aria-required="true"' : ''} ${extra} data-testid="${esc(testid)}">`;
}
/** The field's date as ISO ('' when empty and optional). Throws an error the page can show when it is not valid. */
export function readDate(el) {
  const text = el.value.trim();
  let message = '';
  let iso = '';
  if (!text) { if (el.required) message = t('date.invalid'); }
  else {
    iso = parseDisplayDate(text);
    if (!iso) message = t('date.invalid');
    else if (el.dataset.min && iso < el.dataset.min) message = t('date.beforeMin', { min: toDisplayDate(el.dataset.min) });
  }
  el.toggleAttribute('aria-invalid', !!message);
  if (message) { el.focus(); throw { code: 'DATE_FORMAT', message, field: el.name || el.id }; }
  return iso;
}

// VIEW-10: every date-time people read is office time, like the header clock, not the browser's own time zone.
export const OFFICE_TZ = 'Europe/Berlin';
export function formatStamp(iso) {
  return iso ? new Date(iso).toLocaleString(state.lang === 'de' ? 'de-DE' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: OFFICE_TZ }) : '';
}
export const roomById = (id) => state.rooms.find((r) => r.id === id);
export const buildingById = (id) => state.buildings.find((b) => b.id === id);
export const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `k-${Date.now()}-${Math.random().toString(16).slice(2)}`);
export const statusBadge = (status) => `<span class="badge ${esc(status)}" data-testid="status">${esc(t(`status.${status}`))}</span>`;
export const can = (what) => ({
  write: state.user && state.user.role !== 'auditor',
  admin: state.user && state.user.role === 'admin',                                  // accounts and permissions
  read: state.user && (state.user.role === 'auditor' || state.user.permissions.includes('bookings')),
}[what] ?? !!(state.user && state.user.permissions.includes(what)));                   // AUTH-08: a single permission

// The hours pages offer: from the first building to open to the last to close, on any day (ROOM-07, CONF-02).
export let [DAY_OPEN, DAY_CLOSE] = ['07:00', '21:30'];
export function applyConfig(config) {
  state.config = config;
  state.buildings = config.buildings;
  const spans = config.buildings.flatMap((b) => Object.values(b.openingHours)).filter(Boolean);
  if (spans.length) [DAY_OPEN, DAY_CLOSE] = [spans.map((s) => s[0]).sort()[0], spans.map((s) => s[1]).sort().at(-1)];
}

/** VIEW-16: how many entries are on the page, match the filter and exist. */
export function countText(shown, matching, all) {
  return shown === matching || matching === all ? t('count.simple', { shown, all }) : t('count.paged', { shown, matching, all });
}
export const durationText = (minutes) => {
  const [h, m] = [Math.floor(minutes / 60), minutes % 60];
  return [h ? `${h} h` : '', m ? `${m} min` : ''].filter(Boolean).join(' ');
};
/** A list endpoint read to its last page. */
export async function allPages(path, key) {
  const items = [];
  let cursor = null;
  do {
    const { data } = await api('GET', `${path}${path.includes('?') ? '&' : '?'}limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`);
    items.push(...data[key]);
    cursor = data.nextCursor;
  } while (cursor);
  return items;
}

export function timeOptions(from = DAY_OPEN, to = DAY_CLOSE, step = 15) {
  const out = [];
  for (let m = toMinutes(from); m <= toMinutes(to); m += step) out.push(toTime(m));
  return out;
}

export function nextWorkday(today, from = 1) {
  let day = addDays(today, from);
  while ([0, 6].includes(weekday(day))) day = addDays(day, 1);
  return day;
}

// ---------- feedback ----------
let toastTimer;
export function toast(message) {
  const el = $('#toast');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 5000);
}

export function errorText(error) {
  if (!error) return '';
  if (error.code === 'BOOKING_CONFLICT' && error.details[0]) return error.message;
  if (error.code === 'SERIES_CONFLICT') return `${error.message}: ${error.details.map((d) => `${formatDay(d.date)} (${d.message})`).join(', ')}`;     // REC-02: which dates, and why
  return error.message || String(error);
}

export function showError(target, error) {
  const el = typeof target === 'string' ? $(target) : target;
  if (el) el.textContent = error ? errorText(error) : '';
}

// ---------- accessible form dialog ----------
// fields: [{name, label, type, value, options:[[value,label]], required, min, max, help, testid, hidden}]
let opener = null;
export function openForm({ title, intro = '', fields, submitLabel, onSubmit, testid = 'form-dialog', wide = false, extra = '' }) {
  const dialog = $('#dialog');
  opener = document.activeElement;
  dialog.className = wide ? 'wide' : '';
  dialog.dataset.testid = testid;
  dialog.innerHTML = `
    <form method="dialog" novalidate data-testid="${esc(testid)}-form">
      <h2 id="dialog-title">${esc(title)}</h2>
      ${intro ? `<p class="muted" data-testid="${esc(testid)}-intro">${intro}</p>` : ''}
      ${fields.map(renderField).join('')}
      ${extra}
      <p class="error" role="alert" data-testid="${esc(testid)}-error"></p>
      <div class="actions">
        <button type="button" data-close data-testid="${esc(testid)}-close">${esc(t('close'))}</button>
        <button type="submit" class="primary" data-testid="${esc(testid)}-submit">${esc(submitLabel)}</button>
      </div>
    </form>`;
  const form = $('form', dialog);
  const error = $('.error', dialog);
  $('[data-close]', dialog).addEventListener('click', () => closeDialog());
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = $('[type=submit]', form);
    button.disabled = true;
    error.textContent = '';
    try {
      const keepOpen = await onSubmit(readForm(form, fields), form);
      if (!keepOpen) closeDialog();
    } catch (exc) {
      if (!form.isConnected) { toast(errorText(exc)); return; }      // a question took this form's place (E-47)
      error.textContent = errorText(exc);
      if (exc.requestId) error.dataset.requestId = exc.requestId;
    } finally { button.disabled = false; }
  });
  dialog.showModal();
  const first = $('input:not([type=hidden]), select, textarea', form);
  if (first) first.focus();
  return form;
}

export function closeDialog() {
  const dialog = $('#dialog');
  if (dialog.open) dialog.close();
  if (opener && document.contains(opener)) opener.focus();   // NFR-08: focus returns to what opened the dialog
}

function renderField(f) {
  const id = `f-${f.name}`;
  const common = `id="${id}" name="${esc(f.name)}" data-testid="${esc(f.testid || `field-${f.name}`)}" ${f.required ? 'required aria-required="true"' : ''}`;
  const help = f.help ? `<small class="muted" id="${id}-help">${esc(f.help)}</small>` : '';
  const described = f.help ? `aria-describedby="${id}-help"` : '';
  if (f.type === 'hidden') return `<input type="hidden" ${common} value="${esc(f.value)}">`;
  if (f.type === 'checkbox') {
    return `<label class="check"><input type="checkbox" ${common} ${described} ${f.value ? 'checked' : ''}> ${esc(f.label)}</label>${help}`;
  }
  if (f.type === 'multiselect') {
    // E-11: a list of checkboxes, not a Ctrl-click <select multiple>: works on touch screens and needs no shortcut.
    const values = Array.isArray(f.value) ? f.value : [];
    const testid = esc(f.testid || `field-${f.name}`);
    return `<fieldset class="checklist" id="${id}" data-testid="${testid}" ${described}><legend>${esc(f.label)}</legend>
      ${f.options.map(([value, label]) => `<label class="check"><input type="checkbox" name="${esc(f.name)}" value="${esc(value)}"
        data-testid="${testid}-${esc(value)}" ${values.includes(value) ? 'checked' : ''}> ${esc(label)}</label>`).join('')}
    </fieldset>${help}`;
  }
  if (f.type === 'select') {
    return `<label for="${id}">${esc(f.label)}</label><select ${common} ${described}>
      ${f.options.map(([value, label]) => `<option value="${esc(value)}" ${value === f.value ? 'selected' : ''}>${esc(label)}</option>`).join('')}
    </select>${help}`;
  }
  if (f.type === 'textarea') return `<label for="${id}">${esc(f.label)}</label><textarea ${common} ${described} rows="3" maxlength="${f.max || 200}">${esc(f.value || '')}</textarea>${help}`;
  if (f.type === 'date') {
    return `<label for="${id}">${dateLabel(f.labelKey || 'date')}</label>${dateInput({ name: f.name, id, value: f.value, min: f.min, required: f.required, testid: f.testid || `field-${f.name}`, extra: described })}${help}`;
  }
  const attrs = [f.min !== undefined ? `min="${esc(f.min)}"` : '', f.max !== undefined ? `max="${esc(f.max)}"` : '',
    f.maxlength ? `maxlength="${f.maxlength}"` : '', f.autocomplete ? `autocomplete="${f.autocomplete}"` : 'autocomplete="off"'].join(' ');
  return `<label for="${id}">${esc(f.label)}</label><input type="${f.type || 'text'}" ${common} ${described} ${attrs} value="${esc(f.value ?? '')}">${help}`;
}

function readForm(form, fields) {
  const out = {};
  for (const f of fields) {
    if (f.type === 'multiselect') {
      out[f.name] = [...form.querySelectorAll('input[type=checkbox]')].filter((box) => box.name === f.name && box.checked).map((box) => box.value);
      continue;
    }
    const el = form.elements[f.name];
    if (!el) continue;
    if (f.type === 'date') out[f.name] = readDate(el);
    else if (f.type === 'checkbox') out[f.name] = el.checked;
    else if (f.type === 'number') out[f.name] = el.value === '' ? null : Number(el.value);
    else out[f.name] = el.value;
  }
  return out;
}

export function confirmDialog(message, confirmLabel, testid = 'confirm') {
  // Settles on whichever comes first: confirm, the Close button, Escape, or the dialog closing some other way. The
  // 'close' event alone is not enough: it was seen not to fire in an embedded browser, which left callers waiting.
  return new Promise((resolve) => {
    let settled = false;
    const done = (value) => { if (!settled) { settled = true; resolve(value); } };
    openForm({ title: t('confirm.title'), intro: esc(message), fields: [], submitLabel: confirmLabel, testid,
      onSubmit: async () => { done(true); return false; } });
    const dialog = $('#dialog');
    $('[data-close]', dialog).addEventListener('click', () => done(false), { once: true });
    dialog.addEventListener('cancel', () => done(false), { once: true });
    dialog.addEventListener('close', () => done(false), { once: true });
  });
}
