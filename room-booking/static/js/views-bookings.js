// My bookings (CAL-04), approvals (BR-18), waitlist (BR-22) and the notification inbox (NOTIF-03).
import { closeDialog, $, countText, dateInput, dateLabel, readDate, api, can, esc, formatDay, formatStamp, openForm, roomById, showError, state, statusBadge, t, toast } from './core.js';
import { MAX_LENGTH } from './match.js';
import { bookingWhen, openCancelDialog, openEditDialog, openHistoryDialog, openMoveDialog } from './booking-dialog.js';

// ---------- my bookings ----------
const searchField = (value, testid) => `<label>${esc(t('search.name'))}<input type="search" name="q" maxlength="${MAX_LENGTH}" autocomplete="off" value="${esc(value)}" data-testid="${testid}"></label>`;

export function renderBookings(main, params) {
  const text = params.get('q') || '';                  // SRCH-08: kept in the address and between the three lists
  const link = (v, q) => `#/bookings?${new URLSearchParams({ view: v, ...(q ? { q } : {}) })}`;
  const only = params.get('id');                       // NOTIF-06: opened from a notification, shows just that booking
  const view = only ? 'one' : params.get('view') || 'upcoming';
  main.innerHTML = `
    <h2>${esc(t('bookings.heading'))}</h2>
    <div class="segmented" role="group" aria-label="${esc(t('bookings.which'))}">
      ${['upcoming', 'past', 'all'].map((v) => `<a href="${esc(link(v, text))}" ${v === view ? 'aria-current="page"' : ''} data-testid="bookings-${v}">${esc(t(`bookings.${v}`))}</a>`).join('')}
    </div>
    <form class="filters" id="bookings-form" data-testid="bookings-form">${searchField(text, 'bookings-search')}
      <button type="submit" data-testid="bookings-search-submit">${esc(t('search'))}</button></form>
    <p class="error" role="alert" id="bookings-error" data-testid="bookings-error"></p>
    <p class="muted" id="bookings-similar" data-testid="bookings-similar" aria-live="polite" hidden>${esc(t('search.similar'))}</p>
    <table class="list" data-testid="booking-list"><caption class="sr-only">${esc(t('bookings.heading'))}</caption>
      <thead><tr><th scope="col">${esc(t('when'))}</th><th scope="col">${esc(t('room'))}</th><th scope="col">${esc(t('booking.title'))}</th><th scope="col">${esc(t('booking.organizer'))}</th><th scope="col">${esc(t('booking.people'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
      <tbody id="booking-rows"></tbody></table>
    <p id="bookings-empty" class="muted" data-testid="bookings-empty" hidden>${esc(t('bookings.none'))}</p>
    <p><button type="button" id="more" data-testid="bookings-more" hidden>${esc(t('more'))}</button></p>`;
  $('#bookings-form').addEventListener('submit', (event) => {
    event.preventDefault();
    location.hash = link(only ? 'all' : view, event.target.q.value.trim());
  });
  if (only) loadOne(only); else load(view, null, text);
}

async function loadOne(id) {
  showError('#bookings-error');
  const list = $('#booking-rows');
  try {
    const { data } = await api('GET', `/bookings/${encodeURIComponent(id)}`);
    if (!list.isConnected) return;
    list.innerHTML = row(data);
    list.onclick = (event) => act(event, 'one', () => loadOne(id));
  } catch (error) { showError('#bookings-error', error); }
}

/** CAL-04: over once its end has passed in the building's own time zone, or once it was released as a no-show. */
const isOver = (b) => b.over || b.status === 'released';

async function load(view, cursor = null, text = '') {
  const params = new URLSearchParams({ mine: 'true', limit: '25' });
  if (cursor) params.set('cursor', cursor);
  if (text) params.set('q', text);
  showError('#bookings-error');
  const list = $('#booking-rows');
  try {
    // The API filters by day; which of today's bookings are over depends on the time, so ask for the current one.
    const { data: { today } } = await api('GET', '/config');
    if (view === 'upcoming') { params.set('from', today); params.set('status', 'pending,active,checked_in'); }
    if (view === 'past') params.set('to', today);
    const { data } = await api('GET', `/bookings?${params}`);
    if (!list.isConnected) return;                    // the person has moved on: a late answer belongs to no page (E-30)
    const shown = view === 'all' ? data.bookings : data.bookings.filter((b) => isOver(b) === (view === 'past'));
    $('#booking-rows').insertAdjacentHTML('beforeend', shown.map(row).join(''));
    if (!shown.length && data.nextCursor) { await load(view, data.nextCursor, text); return; }
    $('#bookings-empty').hidden = !!$('#booking-rows').children.length;
    const more = $('#more');
    more.hidden = !data.nextCursor;
    more.onclick = () => load(view, data.nextCursor, text);
    $('#bookings-similar').hidden = !(data.similar && $('#booking-rows').children.length);
    $('#booking-rows').onclick = (event) => act(event, view);
  } catch (error) { showError('#bookings-error', error); }
}

function row(b) {
  const mine = b.organizerId === state.user.id || (state.user.delegators || []).some((d) => d.id === b.organizerId) || can('bookings');
  const actions = [];
  // BR-24: whoever made the booking may cancel it or end it sooner, also when they do not act for the organizer.
  const booker = b.createdBy === state.user.id;
  const invited = (b.attendees || []).some((a) => a.id === state.user.id);
  if (can('write') && ['pending', 'active'].includes(b.status) && !b.started) {
    if (mine && b.needsNewRoom) actions.push(`<button type="button" class="primary" data-move="${esc(b.id)}" data-testid="move-booking">${esc(t('move.title'))}</button>`);
    if (mine) actions.push(`<button type="button" data-edit="${esc(b.id)}" data-testid="edit-booking">${esc(t('change'))}</button>`);
    if (mine || booker) actions.push(`<button type="button" class="danger" data-cancel="${esc(b.id)}" data-testid="cancel-booking">${esc(t('cancel'))}</button>`);
  }
  // VIEW-13: offer Check in only while CHK-01's window is open; before that, say when it opens.
  if (can('write') && b.status === 'active' && b.checkInRequired && !b.over && (mine || invited)) {
    actions.push(b.checkInOpen ? `<button type="button" data-checkin="${esc(b.id)}" data-testid="check-in">${esc(t('checkIn'))}</button>`
      : `<span class="muted" data-testid="check-in-from">${esc(t('bookings.checkInFrom', { time: b.checkInOpensAt }))}</span>`);
  }
  if (can('write') && ['active', 'checked_in'].includes(b.status) && b.started && !b.over && (mine || booker || invited)) actions.push(`<button type="button" data-end="${esc(b.id)}" data-testid="end-early">${esc(t('endEarly'))}</button>`);
  if (b.title !== undefined) {
    actions.push(`<button type="button" class="link" data-history="${esc(b.id)}" data-testid="booking-history">${esc(t('history.link'))}</button>`);
    actions.push(`<a class="link" href="/api/v1/bookings/${encodeURIComponent(b.id)}/calendar.ics" data-testid="booking-ics" download>${esc(t('ics'))}</a>`);
    actions.push(`<a class="link" href="#/help?bookingId=${encodeURIComponent(b.id)}" data-testid="report-problem">${esc(t('bookings.reportProblem'))}</a>`);
  }
  return `<tr data-testid="booking-row" data-booking-id="${esc(b.id)}" data-version="${b.version}">
    <td data-label="${esc(t('when'))}">${esc(bookingWhen(b))}${b.seriesId ? ` <span class="muted" title="${esc(t('series'))}">↻</span>` : ''}${b.originalEnd ? `<br><span class="muted">${esc(t('endedEarly', { end: b.originalEnd }))}</span>` : ''}</td>
    <td data-label="${esc(t('room'))}">${esc(b.roomName)}</td>
    <td data-label="${esc(t('booking.title'))}">${esc(b.title ?? t('private'))}${b.private ? ` <span class="badge">${esc(t('private'))}</span>` : ''}</td>
    <td data-label="${esc(t('booking.organizer'))}">${esc(b.organizerAlias)}<br><span class="muted" data-testid="booked-by">${esc(t('booking.bookedBy', { name: b.createdByName }))}</span></td>
    <td data-label="${esc(t('booking.people'))}">${b.attendeeCount}</td>
    <td data-label="${esc(t('status'))}">${statusBadge(b.status)}${b.needsNewRoom ? ` <span class="badge busy" data-testid="needs-new-room">${esc(t('move.needed'))}</span>` : ''}${b.cancelReason && b.cancelReason !== 'USER_CANCELLED' ? `<br><span class="muted">${esc(t(`reasonCode.${b.cancelReason}`))}</span>` : ''}</td>
    <td class="actions-cell">${actions.join(' ')}</td></tr>`;
}

async function act(event, view, refresh = null) {
  const button = event.target.closest('button');
  if (!button) return;
  const reload = refresh || (() => { if (view === 'all') { location.reload(); return; } $('#booking-rows').innerHTML = ''; load(view, null, new URLSearchParams(location.hash.split('?')[1]).get('q') || ''); });
  const { edit, move, cancel, checkin, end, history } = button.dataset;
  try {
    if (edit) await openEditDialog(edit, reload);
    else if (move) await openMoveDialog((await api('GET', `/bookings/${encodeURIComponent(move)}`)).data, reload);
    else if (cancel) openCancelDialog((await api('GET', `/bookings/${encodeURIComponent(cancel)}`)).data, reload);
    else if (checkin) { await api('POST', `/bookings/${encodeURIComponent(checkin)}/check-in`); toast(t('checkedIn')); reload(); }
    else if (end) { const { data } = await api('POST', `/bookings/${encodeURIComponent(end)}/end`); toast(t('ended', { end: data.end })); reload(); }
    else if (history) await openHistoryDialog(history);
  } catch (error) { showError('#bookings-error', error); }
}

// ---------- all bookings (facilitators: admins and auditors) ----------
// Cancelled, released and rejected bookings are never deleted (soft delete). With no status chosen, the list hides
// them unless "Show removed" is ticked, and says how many it hides. Choosing a status shows exactly that status.
const LIVE = 'pending,active,checked_in';
const REMOVED = 'cancelled,released,rejected';

export function renderAllBookings(main, params) {
  const f = (name) => params.get(name) || '';
  const showRemoved = f('removed') === 'shown';
  main.innerHTML = `
    <h2>${esc(t('all.heading'))}</h2>
    <form id="all-form" class="filters" data-testid="all-filter">
      <label>${esc(t('building'))}<select name="buildingId" data-testid="all-building"><option value="">${esc(t('any'))}</option>
        ${state.buildings.map((b) => `<option value="${esc(b.id)}" ${b.id === f('buildingId') ? 'selected' : ''}>${esc(b.name)}</option>`).join('')}</select></label>
      ${searchField(f('q'), 'all-search')}
      <label>${dateLabel('dateFrom')}${dateInput({ name: 'from', value: f('from') || state.config.today, testid: 'all-from' })}</label>
      <label>${dateLabel('dateTo')}${dateInput({ name: 'to', value: f('to'), testid: 'all-to' })}</label>
      <label>${esc(t('booking.organizer'))}<select name="organizer" data-testid="all-organizer"><option value="">${esc(t('any'))}</option>
        ${state.directory.map((u) => `<option value="${esc(u.id)}" ${u.id === f('organizer') ? 'selected' : ''}>${esc(u.displayName)}</option>`).join('')}</select></label>
      <label>${esc(t('status'))}<select name="status" data-testid="all-status"><option value="">${esc(t('any'))}</option>
        ${['pending', 'active', 'checked_in', 'cancelled', 'released', 'rejected'].map((s) => `<option value="${s}" ${s === f('status') ? 'selected' : ''}>${esc(t(`status.${s}`))}</option>`).join('')}</select></label>
      <label class="check"><input type="checkbox" name="removed" value="shown" ${showRemoved ? 'checked' : ''} ${f('status') ? 'disabled' : ''}
        aria-describedby="all-hidden" data-testid="all-show-removed"> ${esc(t('all.showRemoved'))}</label>
      <button type="submit" class="primary" data-testid="all-submit">${esc(t('search'))}</button>
    </form>
    <p class="error" role="alert" id="bookings-error" data-testid="bookings-error"></p>
    <p class="muted" id="all-total" data-testid="all-total"></p>
    <p class="muted" id="all-similar" data-testid="all-similar" aria-live="polite" hidden>${esc(t('search.similar'))}</p>
    <p class="muted" id="all-hidden" data-testid="all-hidden-removed" aria-live="polite" hidden></p>
    <table class="list" data-testid="all-booking-list"><caption class="sr-only">${esc(t('all.heading'))}</caption>
      <thead><tr><th scope="col">${esc(t('when'))}</th><th scope="col">${esc(t('room'))}</th><th scope="col">${esc(t('booking.title'))}</th><th scope="col">${esc(t('booking.organizer'))}</th><th scope="col">${esc(t('booking.people'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
      <tbody id="booking-rows"></tbody></table>
    <p id="bookings-empty" class="muted" data-testid="bookings-empty" hidden>${esc(t('bookings.none'))}</p>
    <p><button type="button" id="more" data-testid="bookings-more" hidden>${esc(t('more'))}</button></p>`;
  $('#all-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.target;
    const values = { buildingId: form.buildingId.value, organizer: form.organizer.value, status: form.status.value, q: form.q.value.trim() };
    try { values.from = readDate(form.from); values.to = readDate(form.to); } catch (error) { showError('#bookings-error', error); return; }
    const q = new URLSearchParams(['q', 'buildingId', 'from', 'to', 'organizer', 'status'].filter((n) => values[n]).map((n) => [n, values[n]]));
    if (form.removed.checked && !form.status.value) q.set('removed', 'shown');
    location.hash = `#/all?${q}`;
  });
  // Ticking the box applies at once; choosing a status disables it (the status is then the whole filter).
  $('#all-form').removed.addEventListener('change', () => $('#all-form').requestSubmit());
  $('#all-form').status.addEventListener('change', (event) => { $('#all-form').removed.disabled = !!event.target.value; });
  const query = new URLSearchParams({ limit: '50', from: f('from') || state.config.today });
  for (const name of ['q', 'buildingId', 'to', 'organizer', 'status']) if (f(name)) query.set(name, f(name));
  const hiding = !f('status') && !showRemoved;
  if (hiding) query.set('status', LIVE);
  const countHidden = async () => {
    if (!hiding) return;
    const q = new URLSearchParams(query);
    q.set('status', REMOVED);
    q.set('limit', '1');
    const { data } = await api('GET', `/bookings?${q}`);
    if (!list.isConnected) return;
    $('#all-hidden').hidden = data.total === 0;
    $('#all-hidden').textContent = t(data.total === 1 ? 'all.hiddenRemoved.one' : 'all.hiddenRemoved', { n: data.total });
  };
  const list = $('#booking-rows');
  const load = async (cursor) => {
    const q = new URLSearchParams(query);
    if (cursor) q.set('cursor', cursor);
    try {
      const { data } = await api('GET', `/bookings?${q}`);
      if (!list.isConnected) return;                  // E-30
      $('#booking-rows').insertAdjacentHTML('beforeend', data.bookings.map(row).join(''));
      $('#all-total').textContent = countText($('#booking-rows').children.length, data.total, data.unfilteredTotal);
      $('#all-similar').hidden = !data.similar;
      $('#bookings-empty').hidden = data.total > 0;
      $('#more').hidden = !data.nextCursor;
      $('#more').onclick = () => load(data.nextCursor);
      $('#booking-rows').onclick = (event) => act(event, 'all');
      if (!cursor) await countHidden();
    } catch (error) { showError('#bookings-error', error); }
  };
  load();
}

// ---------- approvals ----------
export async function renderApprovals(main) {
  main.innerHTML = `<h2>${esc(t('approvals.heading'))}</h2><p class="error" role="alert" id="approvals-error"></p>
    <p class="muted" id="approvals-count" data-testid="approvals-count" aria-live="polite"></p>
    <table class="list" data-testid="approval-list"><caption class="sr-only">${esc(t('approvals.heading'))}</caption>
    <thead><tr><th scope="col">${esc(t('when'))}</th><th scope="col">${esc(t('room'))}</th><th scope="col">${esc(t('booking.title'))}</th><th scope="col">${esc(t('booking.organizer'))}</th><th scope="col">${esc(t('booking.people'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
    <tbody id="approval-rows"></tbody></table><p class="muted" id="approvals-empty" hidden data-testid="approvals-empty">${esc(t('approvals.none'))}</p>`;
  const own = (b) => state.user.role !== 'admin' && [b.organizerId, b.createdBy, b.requestedBy].includes(state.user.id);      // BR-18
  const reload = async () => {
    const { data } = await api('GET', '/bookings?status=pending&limit=200');
    $('#approval-rows').innerHTML = data.bookings.map((b) => `<tr data-testid="approval-row" data-booking-id="${esc(b.id)}" data-version="${b.version}">
      <td data-label="${esc(t('when'))}">${esc(bookingWhen(b))}</td><td data-label="${esc(t('room'))}">${esc(b.roomName)}</td>
      <td data-label="${esc(t('booking.title'))}">${esc(b.title ?? t('private'))}</td><td data-label="${esc(t('booking.organizer'))}">${esc(b.organizerAlias)}<br><span class="muted">${esc(t('booking.bookedBy', { name: b.createdByName }))}</span></td>
      <td data-label="${esc(t('booking.people'))}">${b.attendeeCount}</td>
      <td>${can('approvals') ? `${own(b) ? `<span class="muted" data-testid="own-request">${esc(t('approvals.own'))}</span>` : `<button type="button" class="primary" data-approve="${esc(b.id)}" data-testid="approve">${esc(t('approve'))}</button>`}
        <button type="button" class="danger" data-reject="${esc(b.id)}" data-testid="reject">${esc(t('reject'))}</button>` : ''}</td></tr>`).join('');
    $('#approvals-empty').hidden = data.bookings.length > 0;
    $('#approvals-count').textContent = countText(data.bookings.length, data.total, data.total);    // of all that wait
  };
  // The request as it is now, with the message above it.
  const changedMeanwhile = async (error) => { await reload(); showError('#approvals-error', error); };
  $('#approval-rows').addEventListener('click', async (event) => {
    const { approve, reject } = event.target.dataset;
    if (!approve && !reject) return;
    const seen = { 'If-Match': `"${event.target.closest('tr').dataset.version}"` };      // BR-19: decide on what this row shows
    showError('#approvals-error');
    try {
      if (approve) { await api('POST', `/bookings/${encodeURIComponent(approve)}/approve`, undefined, seen); toast(t('approved')); reload(); }
      if (reject) {
        openForm({ title: t('reject'), testid: 'reject-dialog', submitLabel: t('reject'),
          fields: [{ name: 'reason', label: t('reject.reason'), type: 'textarea', required: true, testid: 'reject-reason' }],
          onSubmit: async ({ reason }) => {
            try { await api('POST', `/bookings/${encodeURIComponent(reject)}/reject`, { reason }, seen); toast(t('rejected')); reload(); } catch (error) {
              if (error.status !== 412) throw error;
              closeDialog();
              await changedMeanwhile(error);
              return true;
            }
          } });
      }
    } catch (error) {
      if (error.status === 412) await changedMeanwhile(error); else showError('#approvals-error', error);
    }
  });
  try { await reload(); } catch (error) { showError('#approvals-error', error); }
}

// ---------- waitlist ----------
export async function renderWaitlist(main) {
  main.innerHTML = `<h2>${esc(t('waitlist.heading'))}</h2><p class="muted">${esc(t('waitlist.explain'))}</p><p class="error" role="alert" id="wl-error"></p>
    <ul class="cards" id="wl" data-testid="waitlist"></ul>`;
  const reload = async () => {
    const { data } = await api('GET', '/me/waitlist');
    $('#wl').innerHTML = data.entries.map((e) => `<li data-testid="waitlist-entry" data-entry-id="${esc(e.id)}">
      <strong>${esc(e.roomName)}</strong> · ${esc(`${formatDay(e.date)} ${e.start}–${e.end}`)} ${statusBadge(e.status)}
      <br><span class="muted" data-testid="waitlist-contact">${esc(t('waitlist.contact'))}: ${esc(e.contactName)}</span>
      ${e.status === 'offered' ? `<br>${esc(t('waitlist.offeredUntil', { until: formatStamp(e.offeredUntil) }))}
        <button type="button" class="primary" data-claim="${esc(e.id)}" data-testid="claim">${esc(t('waitlist.claim'))}</button>` : ''}
      ${['waiting', 'offered'].includes(e.status) ? `<button type="button" data-leave="${esc(e.id)}" data-testid="leave">${esc(t('waitlist.leave'))}</button>` : ''}</li>`).join('')
      || `<li class="muted">${esc(t('waitlist.none'))}</li>`;
  };
  $('#wl').addEventListener('click', async (event) => {
    const { claim, leave } = event.target.dataset;
    try {
      if (leave) { await api('DELETE', `/waitlist/${encodeURIComponent(leave)}`); reload(); }
      if (claim) {
        openForm({ title: t('waitlist.claim'), testid: 'claim-dialog', submitLabel: t('booking.confirm'),
          fields: [{ name: 'title', label: t('booking.title'), required: true, testid: 'claim-title' },
            { name: 'attendeeCount', label: t('booking.people'), type: 'number', value: 1, min: 1, testid: 'claim-people' }],
          onSubmit: async (values) => {
            const { data } = await api('POST', `/waitlist/${encodeURIComponent(claim)}/claim`, { ...values, requestKey: `claim-${claim}` });
            toast(t(data.status === 'pending' ? 'booking.createdPending' : 'booking.created', { room: data.roomName, start: data.start, end: data.end }));
            reload();
          } });
      }
    } catch (error) { showError('#wl-error', error); }
  });
  try { await reload(); } catch (error) { showError('#wl-error', error); }
}

// ---------- notifications ----------
// NOTIF-06: a notification links to what it is about, so nobody copies IDs or paths out of the text.
function noteLink(n) {
  if (n.supportRequestId) {
    const route = n.type === 'SUPPORT_NEW' ? 'support' : 'help';
    return `<br><a href="#/${route}?id=${encodeURIComponent(n.supportRequestId)}" data-testid="notification-link">${esc(t('notifications.openRequest'))}</a>`;
  }
  if (n.bookingId) return `<br><a href="#/bookings?id=${encodeURIComponent(n.bookingId)}" data-testid="notification-link">${esc(t('notifications.openBooking'))}</a>`;
  if (n.type === 'WAITLIST_OFFER') return `<br><a href="#/waitlist" data-testid="notification-link">${esc(t('notifications.openWaitlist'))}</a>`;
  return '';
}

export async function renderNotifications(main) {
  main.innerHTML = `<h2>${esc(t('nav.notifications'))}</h2>
    <p><button type="button" id="read-all" data-testid="read-all">${esc(t('notifications.readAll'))}</button></p>
    <p class="error" role="alert" id="nt-error"></p><ul class="cards" id="nt" data-testid="notification-list"></ul>`;
  const reload = async () => {
    const { data } = await api('GET', '/me/notifications?limit=100');
    $('#nt').innerHTML = data.notifications.map((n) => `<li class="${n.readAt ? '' : 'unread'}" data-testid="notification" data-notification-id="${esc(n.id)}">
      <strong>${esc(n.subject)}</strong> <span class="muted">${esc(formatStamp(n.createdAt))}</span><br>${esc(n.body)}
      ${noteLink(n)}
      ${n.readAt ? '' : `<br><button type="button" class="link" data-read="${esc(n.id)}" data-testid="mark-read">${esc(t('notifications.markRead'))}</button>`}</li>`).join('')
      || `<li class="muted">${esc(t('notifications.none'))}</li>`;
    document.dispatchEvent(new CustomEvent('unread', { detail: data.unread }));
  };
  $('#nt').addEventListener('click', async (event) => {
    if (event.target.dataset.read) { await api('POST', `/me/notifications/${encodeURIComponent(event.target.dataset.read)}/read`); reload(); }
  });
  $('#read-all').addEventListener('click', async () => { await api('POST', '/me/notifications/read-all'); reload(); });
  try { await reload(); } catch (error) { showError('#nt-error', error); }
}

export { roomById };
