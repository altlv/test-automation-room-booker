// Sign-in (AUTH-01), reports (RPT), audit (AUD-03, AUD-05), settings (NOTIF-04, AUTH-05, CAL-05) and the workshop seat desk (WS-01).
import { $, countText, dateInput, dateLabel, readDate, addDays, api, esc, formatStamp, openForm, showError, state, t, toast } from './core.js';
import { diff } from './booking-dialog.js';
import { registeredTools } from './webmcp.js';

// ---------- sign-in ----------
export function renderSignIn(main, onSignedIn) {
  main.innerHTML = `
    <section class="signin" aria-labelledby="signin-title">
      <h2 id="signin-title">${esc(t('signIn.heading'))}</h2>
      <form id="signin-form" novalidate data-testid="signin-form">
        <label for="signin-user">${esc(t('admin.username'))}</label>
        <input id="signin-user" name="username" autocomplete="username" required data-testid="signin-username">
        <label for="signin-pass">${esc(t('password'))}</label>
        <input id="signin-pass" name="password" type="password" autocomplete="current-password" required data-testid="signin-password">
        <p class="error" role="alert" id="signin-error" data-testid="signin-error"></p>
        <button type="submit" class="primary" data-testid="signin-submit">${esc(t('signIn.submit'))}</button>
      </form>
      <p class="muted">${esc(t('signIn.demo'))}</p>
    </section>`;
  $('#signin-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    showError('#signin-error');
    try {
      const { data } = await api('POST', '/auth/login', { username: form.username.value, password: form.password.value });
      state.csrf = data.csrfToken;
      await onSignedIn(data.user);
    } catch (error) { showError('#signin-error', error); form.password.select(); }
  });
  $('#signin-user').focus();
}

// ---------- reports ----------
export function renderReports(main, params) {
  const kind = params.get('kind') || 'utilization';
  const to = params.get('to') || state.config.today;
  const from = params.get('from') || addDays(to, -6);
  main.innerHTML = `
    <h2>${esc(t('reports.heading'))}</h2>
    <form id="report-form" class="filters" data-testid="report-form">
      <label>${esc(t('reports.kind'))}<select name="kind" data-testid="report-kind">${['utilization', 'no-shows', 'right-sizing']
        .map((k) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${esc(t(`reports.${k}`))}</option>`).join('')}</select></label>
      <label>${dateLabel('dateFrom')}${dateInput({ name: 'from', value: from, required: true, testid: 'report-from' })}</label>
      <label>${dateLabel('dateTo')}${dateInput({ name: 'to', value: to, required: true, testid: 'report-to' })}</label>
      <button type="submit" class="primary" data-testid="report-submit">${esc(t('reports.show'))}</button>
      <a class="button" data-testid="report-csv" href="/api/v1/reports/${encodeURIComponent(kind)}?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}&format=csv" download>${esc(t('reports.csv'))}</a>
    </form>
    <p class="error" role="alert" id="report-error" data-testid="report-error"></p>
    <div id="report" data-testid="report"></div>`;
  $('#report-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const f = event.target;
    let dates;
    try { dates = [readDate(f.from), readDate(f.to)]; } catch (error) { showError('#report-error', error); return; }
    location.hash = `#/reports?kind=${f.kind.value}&from=${dates[0]}&to=${dates[1]}`;
  });
  loadReport(kind, from, to);
}

const pct = (v) => (v === null || v === undefined ? '–' : `${v.toFixed(1)} %`);

async function loadReport(kind, from, to) {
  try {
    const { data } = await api('GET', `/reports/${kind}?from=${from}&to=${to}`);
    let head;
    let rows;
    if (kind === 'utilization') {
      head = ['room', 'reports.openHours', 'reports.bookedHours', 'reports.booked', 'reports.checkedIn'];
      rows = data.rows.map((r) => [r.roomName, (r.openMinutes / 60).toFixed(1), (r.bookedMinutes / 60).toFixed(1), pct(r.bookedPercent), pct(r.checkedInPercent)]);
    } else if (kind === 'no-shows') {
      head = ['reports.who', 'reports.released', 'reports.checkedInCount', 'reports.noShowRate'];
      rows = [...data.rooms.map((r) => [`${t('room')}: ${r.name}`, r.released, r.checkedIn, pct(r.noShowPercent)]),
        ...data.organizers.map((r) => [`${t('booking.organizer')}: ${r.name}`, r.released, r.checkedIn, pct(r.noShowPercent)])];
    } else {
      head = ['room', 'seats', 'reports.bookings', 'reports.undersized', 'reports.undersizedShare'];
      rows = data.rows.map((r) => [r.roomName, r.capacity, r.bookings, r.undersizedBookings, pct(r.undersizedPercent)]);
    }
    $('#report').innerHTML = `<table class="list" data-testid="report-table"><caption class="sr-only">${esc(t(`reports.${kind}`))}</caption>
      <thead><tr>${head.map((h) => `<th scope="col">${esc(t(h))}</th>`).join('')}</tr></thead>
      <tbody>${rows.map((r) => `<tr data-testid="report-row">${r.map((c, i) => `<td data-label="${esc(t(head[i]))}">${esc(c)}</td>`).join('')}</tr>`).join('')
        || `<tr><td colspan="${head.length}" class="muted">${esc(t('reports.none'))}</td></tr>`}</tbody></table>`;
  } catch (error) { showError('#report-error', error); }
}

// ---------- audit ----------
// VIEW-14: people by name; the user ID stays in the tooltip for anyone searching by ID.
function personName(id) {
  const person = state.directory.find((u) => u.id === id);
  return person ? person.displayName : (id === 'anonymous' ? t('audit.anonymous') : id);
}

// AUD-01: enough to trace an entry back: who, signed in how, in which request, and what changed.
function traceHtml(e) {
  const via = { session: t('audit.viaSession'), system: t('audit.viaSystem') }[e.via] || (e.via ? t('audit.viaToken', { id: e.via }) : '');
  return [[t('audit.actor'), `${e.actorName || personName(e.actor)} (${e.actor})`], [t('audit.how'), via], [t('audit.request'), e.requestId],
    [t('audit.changes'), diff(e.before, e.after)]].filter(([, value]) => value)
    .map(([label, value]) => `<p class="trace"><strong>${esc(label)}:</strong> ${esc(value)}</p>`).join('');
}

// AUD-05: the two filters by kind of event. The server says which actions belong to which category; choosing a category
// leaves only its actions to choose from. Until the answer is there, the filter in use stays as it is.
async function auditTypes(form, params) {
  const option = (value, text, chosen) => `<option value="${esc(value)}" ${value === chosen ? 'selected' : ''}>${esc(text)}</option>`;
  const { category, action } = form;
  const inUse = params.get('category') || '';
  const actionInUse = params.get('action') || '';
  const names = inUse.split(',').map((c) => t(`auditCategory.${c}`)).join(', ');     // a link can name more than one
  category.innerHTML = option('', t('any')) + (inUse ? option(inUse, names, inUse) : '');
  action.innerHTML = option('', t('any')) + (actionInUse ? option(actionInUse, t(`action.${actionInUse}`), actionInUse) : '');
  let types;
  try { types = (await api('GET', '/audit/event-types')).data.categories; } catch (error) { showError('#audit-error', error); return; }
  category.innerHTML = option('', t('any')) + (inUse.includes(',') ? option(inUse, names, inUse) : '') + types.map((c) => option(c.id, t(`auditCategory.${c.id}`), inUse)).join('');
  const drawActions = (chosen) => {
    const wanted = category.value ? category.value.split(',') : types.map((c) => c.id);
    action.innerHTML = option('', t('any')) + types.filter((c) => wanted.includes(c.id)).map((c) => `<optgroup label="${esc(t(`auditCategory.${c.id}`))}">${
      c.actions.map((a) => option(a, t(`action.${a}`), chosen)).join('')}</optgroup>`).join('');
  };
  drawActions(actionInUse);
  category.addEventListener('change', () => drawActions(action.value));
}

export function renderAudit(main, params) {
  const filters = ['from', 'to', 'category', 'action', 'actor', 'entity'];
  const query = new URLSearchParams(filters.filter((f) => params.get(f)).map((f) => [f, params.get(f)]));
  main.innerHTML = `
    <h2>${esc(t('audit.heading'))}</h2>
    <form id="audit-form" class="filters" data-testid="audit-form">
      <label>${dateLabel('dateFrom')}${dateInput({ name: 'from', value: params.get('from') || '', testid: 'audit-from' })}</label>
      <label>${dateLabel('dateTo')}${dateInput({ name: 'to', value: params.get('to') || '', testid: 'audit-to' })}</label>
      <label>${esc(t('audit.category'))}<select name="category" data-testid="audit-category"></select></label>
      <label>${esc(t('audit.action'))}<select name="action" data-testid="audit-action"></select></label>
      <label>${esc(t('audit.actor'))}<input name="actor" value="${esc(params.get('actor') || '')}" data-testid="audit-actor" placeholder="U-ADA"></label>
      <label>${esc(t('audit.entity'))}<select name="entity" data-testid="audit-entity">${['', 'booking', 'building', 'configuration', 'floor', 'room', 'user', 'closure', 'maintenance', 'series', 'waitlist', 'api_token', 'support']
        .map((e) => `<option value="${e}" ${e === (params.get('entity') || '') ? 'selected' : ''}>${esc(e || t('any'))}</option>`).join('')}</select></label>
      <button type="submit" class="primary" data-testid="audit-submit">${esc(t('search'))}</button>
      <a class="button" href="/api/v1/audit?${query}${query.toString() ? '&' : ''}format=csv" download data-testid="audit-csv">${esc(t('reports.csv'))}</a>
    </form>
    <p class="error" role="alert" id="audit-error" data-testid="audit-error"></p>
    <p class="muted" id="audit-count" data-testid="audit-count" aria-live="polite"></p>
    <table class="list" data-testid="audit-list"><caption class="sr-only">${esc(t('audit.heading'))}</caption>
      <thead><tr><th scope="col">${esc(t('when'))}</th><th scope="col">${esc(t('audit.actor'))}</th><th scope="col">${esc(t('audit.action'))}</th><th scope="col">${esc(t('audit.entity'))}</th><th scope="col">${esc(t('audit.details'))}</th></tr></thead>
      <tbody id="audit-rows"></tbody></table>
    <p><button type="button" id="audit-more" hidden data-testid="audit-more">${esc(t('more'))}</button></p>`;
  auditTypes($('#audit-form'), params);
  $('#audit-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const f = event.target;
    const values = Object.fromEntries(filters.map((n) => [n, f[n].value]));
    try { values.from = readDate(f.from); values.to = readDate(f.to); } catch (error) { showError('#audit-error', error); return; }
    location.hash = `#/audit?${new URLSearchParams(filters.filter((n) => values[n]).map((n) => [n, values[n]]))}`;
  });
  const list = $('#audit-rows');
  const load = async (cursor) => {
    const q = new URLSearchParams(query);
    q.set('limit', '50');
    if (cursor) q.set('cursor', cursor);
    try {
      const { data } = await api('GET', `/audit?${q}`);
      if (!list.isConnected) return;                  // a late answer to a filter no longer in use (E-30)
      $('#audit-rows').insertAdjacentHTML('beforeend', data.entries.map((e) => `<tr data-testid="audit-row"><td data-label="${esc(t('when'))}">${esc(formatStamp(e.at))}</td><td data-label="${esc(t('audit.actor'))}" data-testid="audit-actor-name" title="${esc(e.actor)}">${esc(e.actorName || personName(e.actor))}</td>
        <td data-label="${esc(t('audit.action'))}">${esc(t(`action.${e.action}`))}<br><span class="muted" data-testid="audit-kind">${esc(t(`auditCategory.${e.category}`))} · ${esc(e.action)}</span></td><td data-label="${esc(t('audit.entity'))}">${esc(e.entity)} ${esc(e.entityId || '')}</td>
        <td data-label="${esc(t('audit.details'))}"><details data-testid="audit-details"><summary data-testid="audit-show">${esc(t('audit.show'))}</summary>${traceHtml(e)}</details></td></tr>`).join(''));
      $('#audit-count').textContent = countText(list.children.length, data.total, data.unfilteredTotal);
      const more = $('#audit-more');
      more.hidden = !data.nextCursor;
      more.onclick = () => load(data.nextCursor);
    } catch (error) { showError('#audit-error', error); }
  };
  load();
}

// ---------- settings ----------
export async function renderSettings(main) {
  main.innerHTML = `
    <h2>${esc(t('settings.heading'))}</h2>
    <p class="error" role="alert" id="settings-error"></p>
    <div id="settings-body"></div>`;
  // Everything is drawn at once, when the answers are there (VIEW-18). Drawn earlier, the list of notifications arrived
  // above the buttons and pushed them away under the mouse, so a click did nothing (E-50).
  const body = main.querySelector('#settings-body');
  let [prefs, tokens, feed] = [{ preferences: [] }, { tokens: [] }, null];
  try {
    [prefs, tokens, feed] = (await Promise.all([api('GET', '/me/notification-preferences'), api('GET', '/me/tokens'), api('GET', '/me/calendar-feed')])).map((r) => r.data);
  } catch (error) { if (body.isConnected) showError('#settings-error', error); }
  if (!body.isConnected) return;          // another page was opened meanwhile
  body.innerHTML = `
    <section class="panel" aria-labelledby="prefs-h"><h3 id="prefs-h">${esc(t('settings.notifications'))}</h3><form id="prefs" data-testid="prefs-form"></form></section>
    <section class="panel" aria-labelledby="tokens-h"><h3 id="tokens-h">${esc(t('settings.tokens'))}</h3>
      <p class="muted">${esc(t('settings.tokensHelp'))}</p>
      <ul id="tokens" data-testid="token-list"></ul>
      <button type="button" id="new-token" data-testid="new-token">${esc(t('settings.newToken'))}</button>
      <p id="token-once" class="notice" data-testid="token-once" hidden></p></section>
    <section class="panel" aria-labelledby="feed-h"><h3 id="feed-h">${esc(t('settings.feed'))}</h3>
      <p><code id="feed-url" data-testid="feed-url"></code></p>
      <button type="button" id="regen-feed" data-testid="regen-feed">${esc(t('settings.regenerate'))}</button></section>
    <section class="panel" aria-labelledby="agent-h" data-testid="agent-tools"><h3 id="agent-h">${esc(t('agent.heading'))}</h3>
      <p>${esc(registeredTools.length ? t('agent.on', { tools: registeredTools.join(', ') }) : t('agent.off'))}</p></section>
    <section class="panel" aria-labelledby="pw-h"><h3 id="pw-h">${esc(t('settings.password'))}</h3>
      <button type="button" id="change-pw" data-testid="change-password">${esc(t('settings.changePassword'))}</button></section>`;
  $('#prefs').addEventListener('change', async (event) => {
    try { await api('PUT', '/me/notification-preferences', { [event.target.name]: event.target.checked }); toast(t('saved')); } catch (error) { showError('#settings-error', error); }
  });
  const renderTokens = (list) => {
    $('#tokens').innerHTML = list.map((k) => `<li data-testid="token">${esc(k.name)} · ${esc(formatStamp(k.createdAt))} ${k.revokedAt ? `<span class="badge cancelled">${esc(t('settings.revoked'))}</span>`
      : `<button type="button" class="danger" data-revoke="${esc(k.id)}" data-testid="revoke-token">${esc(t('settings.revoke'))}</button>`}</li>`).join('');
  };
  $('#tokens').addEventListener('click', async (event) => {
    if (event.target.dataset.revoke) { await api('DELETE', `/me/tokens/${encodeURIComponent(event.target.dataset.revoke)}`); renderTokens((await api('GET', '/me/tokens')).data.tokens); }
  });
  $('#new-token').addEventListener('click', () => openForm({ title: t('settings.newToken'), testid: 'token-dialog', submitLabel: t('save'),
    fields: [{ name: 'name', label: t('admin.name'), required: true, testid: 'token-name' }],
    onSubmit: async ({ name }) => {
      const { data } = await api('POST', '/me/tokens', { name });
      const note = $('#token-once');
      note.hidden = false;
      note.textContent = t('settings.tokenOnce', { token: data.token });
      renderTokens((await api('GET', '/me/tokens')).data.tokens);
    } }));
  const showFeed = (url) => { $('#feed-url').textContent = `${location.origin}${url}`; };
  $('#regen-feed').addEventListener('click', async () => { showFeed((await api('POST', '/me/calendar-feed')).data.feedUrl); toast(t('settings.regenerated')); });
  $('#change-pw').addEventListener('click', () => openForm({ title: t('settings.changePassword'), testid: 'password-dialog', submitLabel: t('save'),
    fields: [{ name: 'currentPassword', label: t('settings.current'), type: 'password', required: true, autocomplete: 'current-password', testid: 'pw-current' },
      { name: 'newPassword', label: t('settings.new'), type: 'password', required: true, autocomplete: 'new-password', help: t('admin.passwordHelp'), testid: 'pw-new' }],
    onSubmit: async (v) => { await api('POST', '/auth/password', v); toast(t('saved')); } }));
  $('#prefs').innerHTML = prefs.preferences.map((p) => `<label class="check"><input type="checkbox" name="${esc(p.type)}" ${p.enabled ? 'checked' : ''} ${p.mandatory ? 'disabled' : ''}
    data-testid="pref-${esc(p.type)}"> ${esc(t(`notif.${p.type}`))}${p.mandatory ? ` <span class="muted">(${esc(t('settings.mandatory'))})</span>` : ''}</label>`).join('');
  renderTokens(tokens.tokens);
  if (feed) showFeed(feed.feedUrl);
}

// ---------- workshop seat desk ----------
export async function renderWorkshops(main) {
  main.innerHTML = `
    <h2>${esc(t('workshops.heading'))}</h2>
    <table class="list" data-testid="session-list"><caption class="sr-only">${esc(t('workshops.heading'))}</caption>
      <thead><tr><th scope="col">${esc(t('workshops.session'))}</th><th scope="col">${esc(t('booking.title'))}</th><th scope="col">${esc(t('workshops.capacity'))}</th><th scope="col">${esc(t('workshops.reserved'))}</th><th scope="col">${esc(t('workshops.remaining'))}</th></tr></thead>
      <tbody id="session-rows"></tbody></table>
    <div id="workshop-forms" hidden>
    <h3>${esc(t('workshops.reserve'))}</h3>
    <form id="reserve-form" class="filters" data-testid="reserve-form" novalidate>
      <label>${esc(t('workshops.session'))}<select name="sessionId" id="reserve-session" data-testid="reserve-session"></select></label>
      <label>${esc(t('workshops.alias'))}<input name="attendeeAlias" required data-testid="reserve-alias" autocomplete="off"></label>
      <label>${esc(t('workshops.key'))}<input name="requestKey" required data-testid="reserve-key" autocomplete="off"></label>
      <button type="submit" class="primary" data-testid="reserve-submit">${esc(t('workshops.reserveButton'))}</button>
    </form>
    <p class="error" role="alert" id="reserve-error" data-testid="reserve-error"></p>
    <h3>${esc(t('workshops.lookup'))}</h3>
    <form id="lookup-form" class="filters" data-testid="lookup-form" novalidate>
      <label>${esc(t('workshops.reservationId'))}<input name="reservationId" required data-testid="lookup-id" autocomplete="off"></label>
      <button type="submit" data-testid="lookup-submit">${esc(t('workshops.lookupButton'))}</button>
    </form>
    <p class="error" role="alert" id="lookup-error" data-testid="lookup-error"></p>
    <div id="lookup-result" data-testid="lookup-result"></div>
    </div>`;
  const forms = $('#workshop-forms');          // below the list: shown once it no longer pushes them down (VIEW-18)
  const loadSessions = async () => {
    const { data } = await api('GET', '/sessions');
    $('#session-rows').innerHTML = data.sessions.map((s) => `<tr data-testid="session-row" data-session-id="${esc(s.id)}"><td data-label="${esc(t('workshops.session'))}">${esc(s.id)}</td><td data-label="${esc(t('booking.title'))}">${esc(s.title)}</td><td data-label="${esc(t('workshops.capacity'))}">${s.capacity}</td>
      <td data-label="${esc(t('workshops.reserved'))}" data-testid="session-active">${s.activeCount}</td><td data-label="${esc(t('workshops.remaining'))}" data-testid="session-remaining">${s.remainingSeats}</td></tr>`).join('');
    const select = $('#reserve-session');
    const current = select.value;
    select.innerHTML = data.sessions.map((s) => `<option value="${esc(s.id)}">${esc(`${s.id} – ${s.title}`)}</option>`).join('');
    if (current) select.value = current;
  };
  const show = (r) => {
    $('#lookup-result').innerHTML = `<p data-testid="reservation-detail"><strong data-testid="reservation-id">${esc(r.id)}</strong>: ${esc(r.attendeeAlias)} · ${esc(r.sessionId)} · ${esc(r.requestKey)}
      <span class="badge ${esc(r.status)}" data-testid="reservation-status">${esc(t(`status.${r.status}`))}</span>
      ${r.status === 'active' ? `<button type="button" class="danger" data-cancel="${esc(r.id)}" data-testid="cancel-reservation">${esc(t('cancel'))}</button>` : ''}</p>`;
  };
  $('#reserve-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const f = event.target;
    showError('#reserve-error');
    try {
      const { status, data } = await api('POST', '/reservations', { sessionId: f.sessionId.value, attendeeAlias: f.attendeeAlias.value, requestKey: f.requestKey.value });
      toast(status === 201 ? t('workshops.reserved', { id: data.id }) : t('workshops.replay', { id: data.id, status: t(`status.${data.status}`) }));
      $('#lookup-form').reservationId.value = data.id;
      show(data);
      loadSessions();
    } catch (error) { showError('#reserve-error', error); }
  });
  $('#lookup-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    showError('#lookup-error');
    $('#lookup-result').innerHTML = '';
    try { show((await api('GET', `/reservations/${encodeURIComponent(event.target.reservationId.value.trim())}`)).data); } catch (error) { showError('#lookup-error', error); }
  });
  $('#lookup-result').addEventListener('click', async (event) => {
    if (!event.target.dataset.cancel) return;
    try { show((await api('POST', `/reservations/${encodeURIComponent(event.target.dataset.cancel)}/cancel`, {})).data); loadSessions(); } catch (error) { showError('#lookup-error', error); }
  });
  try { await loadSessions(); } catch (error) { if (forms.isConnected) showError('#reserve-error', error); }
  forms.hidden = false;
}
