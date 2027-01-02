// Facility admin: floors (ROOM-09), rooms (ROOM-01, ROOM-04..07), maintenance (ROOM-06), closures (CLOS), everyone's waitlist (BR-25), users and delegation (AUTH-06).
import { find, MAX_LENGTH } from './match.js';
import { $, allPages, api, applyConfig, buildingById, can, confirmDialog, countText, offLimitsText, roomDates, toDisplayDate, durationText, esc, formatDay, formatStamp, openForm, showError, state, statusBadge, t, timeOptions, toast } from './core.js';

const EQUIPMENT = ['projector', 'screen', 'whiteboard', 'video', 'phone'];
const ACCESS = ['step-free', 'hearing-loop', 'adjustable-table'];
const ROLES = ['employee', 'assistant', 'admin', 'auditor'];

const SECTIONS = { floors, rooms, closures, waitlist, users, settings };
const PERMISSIONS = ['floors', 'rooms', 'closures', 'waitlist', 'bookings', 'approvals', 'support', 'reports', 'audit', 'settings'];
/** AUTH-08: the sections this person may use; accounts are for facility admins only. */
export const adminSections = () => Object.keys(SECTIONS).filter((s) => can(s === 'users' ? 'admin' : s));

export function renderAdmin(main, params) {
  const mine = adminSections();
  const section = mine.includes(params.get('section')) ? params.get('section') : mine.includes('rooms') ? 'rooms' : mine[0];
  main.innerHTML = `
    <h2>${esc(t('admin.heading'))}</h2>
    <div class="segmented" role="group" aria-label="${esc(t('admin.heading'))}">
      ${mine.map((s) => `<a href="#/admin?section=${s}" ${s === section ? 'aria-current="page"' : ''} data-testid="admin-${s}">${esc(t(`admin.${s}`))}</a>`).join('')}
    </div>
    <p class="error" role="alert" id="admin-error" data-testid="admin-error"></p>
    <div id="admin-body"></div>`;
  SECTIONS[section]().catch((error) => showError('#admin-error', error));
}

// Every admin list: a "new" button, filters that apply at once, "Showing x of y" (VIEW-16) and a table. The numbers are
// counted from the entries themselves. Filters stay as chosen when the list is read again after a change.
const chosen = {};
function adminList(body, { name, create, filters, items, columns, row, act, text }) {
  chosen[name] ||= { q: '', ...Object.fromEntries(filters.map((f) => [f.name, f.options ? '' : false])) };
  const values = chosen[name];
  body.innerHTML = `<p><button type="button" class="primary" data-testid="${create.testid}">${esc(create.label)}</button></p>
    <form class="filters" data-testid="${name}-filters"><label>${esc(t('search.name'))}<input type="search" name="q" maxlength="${MAX_LENGTH}" autocomplete="off" value="${esc(values.q)}" data-testid="${name}-search"></label>${filters.map((f) => (f.options
    ? `<label>${esc(f.label)}<select name="${f.name}" data-testid="${name}-filter-${f.name}"><option value="">${esc(t('any'))}</option>
        ${f.options.map(([v, label]) => `<option value="${esc(v)}" ${v === values[f.name] ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select></label>`
    : `<label class="check"><input type="checkbox" name="${f.name}" ${values[f.name] ? 'checked' : ''} data-testid="${name}-filter-${f.name}"> ${esc(f.label)}</label>`)).join('')}</form>
    <p class="muted" data-testid="${name}-count" aria-live="polite"></p>
    <p class="muted" data-testid="${name}-similar" aria-live="polite" hidden>${esc(t('search.similar'))}</p>
    <table class="list" data-testid="${name}-list"><caption class="sr-only">${esc(t(columns.caption))}</caption>
    <thead><tr>${columns.heads.map((h) => `<th scope="col">${esc(h)}</th>`).join('')}<th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead><tbody></tbody></table>`;
  const form = $('form', body);
  const draw = () => {
    const kept = items.filter((item) => filters.every((f) => f.keep(item, values[f.name])));
    const { items: shown, similar } = find(kept.map((item) => [item, text(item)]), values.q);        // SRCH-08
    $(`[data-testid="${name}-similar"]`, body).hidden = !similar;
    $('tbody', body).innerHTML = shown.map(row).join('') || `<tr data-testid="${name}-none"><td colspan="${columns.heads.length + 1}" class="muted">${esc(t('admin.none'))}</td></tr>`;
    $(`[data-testid="${name}-count"]`, body).textContent = countText(shown.length, shown.length, items.length);
  };
  form.addEventListener('submit', (event) => event.preventDefault());
  form.addEventListener('change', () => {
    for (const f of filters) values[f.name] = f.options ? form.elements[f.name].value : form.elements[f.name].checked;
    draw();
  });
  form.elements.q.addEventListener('input', () => { values.q = form.elements.q.value; draw(); });
  $(`[data-testid="${create.testid}"]`, body).addEventListener('click', create.open);
  $('tbody', body).addEventListener('click', async (event) => {
    if (!event.target.closest('button')) return;
    showError('#admin-error');
    try { await act(event.target.closest('button').dataset); } catch (error) { showError('#admin-error', error); }
  });
  draw();
}
const buildingFilter = () => ({ name: 'building', label: t('building'), options: state.buildings.map((b) => [b.id, b.name]), keep: (item, v) => !v || item.buildingId === v });
const activeFilter = (off) => ({ name: 'status', label: t('status'), options: [['active', t('active')], ['inactive', off]], keep: (item, v) => !v || item.active === (v === 'active') });
const activeBadge = (active, off) => `<span class="badge ${active ? 'free' : 'busy'}" data-testid="entry-status">${esc(active ? t('active') : off)}</span>`;

async function refreshRooms() {
  state.rooms = (await api('GET', '/rooms?includeInactive=true')).data.rooms;
}

// ---------- floors (ROOM-09) ----------
async function floors() {
  const body = $('#admin-body');
  const items = (await api('GET', '/floors?includeRemoved=true')).data.floors;
  if (!body.isConnected) return;
  const path = (building, id) => `/buildings/${encodeURIComponent(building)}/floors/${id}`;
  adminList(body, {
    name: 'floor', items, text: (f) => `${f.name} ${f.id} ${f.buildingName}`, create: { label: t('admin.newFloor'), testid: 'new-floor', open: () => floorForm() },
    filters: [buildingFilter(), { name: 'removed', label: t('admin.showRemoved'), keep: (f, v) => v || f.active }],
    columns: { caption: 'admin.floors', heads: [t('building'), t('admin.floorId'), t('admin.name'), t('admin.floorRooms'), t('status')] },
    row: (f) => `<tr data-testid="floor-row" data-floor="${esc(f.buildingId)}/${f.id}">
      <td data-label="${esc(t('building'))}">${esc(f.buildingName)}</td><td data-label="${esc(t('admin.floorId'))}">${f.id}</td>
      <td data-label="${esc(t('admin.name'))}">${esc(f.name)}</td><td data-label="${esc(t('admin.floorRooms'))}">${f.roomCount}</td>
      <td data-label="${esc(t('status'))}">${activeBadge(f.active, t('admin.removed'))}</td>
      <td class="actions-cell">${f.active ? `<button type="button" data-edit="${f.id}" data-building="${esc(f.buildingId)}" data-testid="edit-floor">${esc(t('change'))}</button>
        <button type="button" class="danger" data-remove="${f.id}" data-building="${esc(f.buildingId)}" data-testid="remove-floor">${esc(t('admin.remove'))}</button>`
    : `<button type="button" data-restore="${f.id}" data-building="${esc(f.buildingId)}" data-testid="restore-floor">${esc(t('admin.restore'))}</button>`}</td></tr>`,
    act: async ({ building, edit, remove, restore }) => {
      if (edit) { floorForm(items.find((f) => f.buildingId === building && f.id === Number(edit))); return; }
      await api('PATCH', path(building, remove ?? restore), { active: remove === undefined });
      toast(t('saved'));
      await floors();
    },
  });

  function floorForm(floor) {
    openForm({ title: floor ? t('admin.editRoom', { name: floor.name }) : t('admin.newFloor'), testid: 'floor-dialog', submitLabel: t('save'),
      fields: [...(floor ? [] : [{ name: 'buildingId', label: t('building'), type: 'select', value: 'B-HQ', options: state.buildings.map((b) => [b.id, b.name]), testid: 'floor-building' },
        { name: 'id', label: t('admin.floorId'), type: 'number', min: -5, max: 100, required: true, testid: 'floor-id' }]),
      { name: 'name', label: t('admin.name'), value: floor ? floor.name : '', required: true, maxlength: 40, testid: 'floor-name' }],
      onSubmit: async ({ buildingId, id, name }) => {
        if (floor) await api('PATCH', path(floor.buildingId, floor.id), { name });
        else await api('POST', `/buildings/${encodeURIComponent(buildingId)}/floors`, { id, name });
        toast(t('saved'));
        await floors();
      } });
  }
}

// ---------- rooms (ROOM-01, ROOM-04, ROOM-05) ----------
async function rooms() {
  const body = $('#admin-body');
  await refreshRooms();
  const floorList = (await api('GET', '/floors')).data.floors;
  if (!body.isConnected) return;
  adminList(body, {
    name: 'admin-room', items: state.rooms, text: (r) => `${r.name} ${r.id} ${r.buildingName} ${r.floorName}`, create: { label: t('admin.newRoom'), testid: 'new-room', open: () => roomForm(null, floorList) },
    filters: [buildingFilter(), activeFilter(t('inactive')), { name: 'bookable', label: t('admin.bookable'), options: [['yes', t('yes')], ['no', t('no')]], keep: (r, v) => !v || r.bookable === (v === 'yes') }],
    columns: { caption: 'admin.rooms', heads: [t('room'), t('building'), t('seats'), t('admin.policies'), t('status')] },
    row: (r) => `<tr data-testid="admin-room-row" data-room-id="${esc(r.id)}">
      <td data-label="${esc(t('room'))}">${esc(r.name)} <span class="muted">${esc(r.id)}</span>${r.notes ? `<br><span class="muted">${esc(r.notes)}</span>` : ''}</td>
      <td data-label="${esc(t('building'))}">${esc(r.buildingName)}, ${esc(t('floor'))} ${r.floor} (${esc(r.floorName)})</td>
      <td data-label="${esc(t('seats'))}">${r.capacity}${r.sizeM2 ? ` <span class="muted">· ${r.sizeM2} m²</span>` : ''}</td>
      <td data-label="${esc(t('admin.policies'))}" class="muted">${esc(policyText(r.policies))}</td>
      <td data-label="${esc(t('status'))}">${activeBadge(r.active, t('inactive'))}${r.bookable ? '' : ` <span class="badge busy" data-testid="room-not-bookable">${esc(offLimitsText(r))}</span>`}
        ${roomDates(r) ? `<br><span class="muted" data-testid="room-dates">${esc(roomDates(r))}</span>` : ''}</td>
      <td class="actions-cell"><button type="button" data-edit="${esc(r.id)}" data-testid="edit-room">${esc(t('change'))}</button>
        <button type="button" data-maint="${esc(r.id)}" data-testid="add-maintenance">${esc(t('admin.maintenance'))}</button>
        ${r.active ? `<button type="button" class="danger" data-off="${esc(r.id)}" data-testid="deactivate-room">${esc(t('admin.deactivate'))}</button>`
    : `<button type="button" data-on="${esc(r.id)}" data-testid="activate-room">${esc(t('admin.activate'))}</button>`}</td></tr>`,
    act: async ({ edit, maint, off, on }) => {
      if (edit) roomForm(state.rooms.find((r) => r.id === edit), floorList);
      if (maint) maintenanceForm(maint);
      if (off && await confirmDialog(t('admin.deactivateConfirm'), t('admin.deactivate'), 'deactivate-confirm')) {
        const { data } = await api('POST', `/rooms/${encodeURIComponent(off)}/deactivate`);
        toast(t('admin.deactivated', { moved: data.movedBookings.length, n: data.cancelledBookings.length }));
        await rooms();
      }
      if (on) { await api('POST', `/rooms/${encodeURIComponent(on)}/activate`); await rooms(); }
    },
  });
}

function policyText(p) {
  return [p.requiresApproval ? t('admin.approval') : '', p.bufferMinutes ? t('booking.buffer', { m: p.bufferMinutes }) : '',
    p.checkInRequired ? '' : t('admin.noCheckIn'),
    p.maxDurationMinutes !== state.config.rules.maxDurationMinutes ? t('admin.maxDuration', { m: durationText(p.maxDurationMinutes) }) : ''].filter(Boolean).join(' · ');
}

// Only what the form changed is sent, so saving a note cannot undo what someone else changed while the form was open.
function changedOnly(body, opened) {
  const same = (a, b) => JSON.stringify(Array.isArray(a) ? [...a].sort() : a ?? null) === JSON.stringify(Array.isArray(b) ? [...b].sort() : b ?? null);
  const pick = (now, then) => Object.fromEntries(Object.entries(now).filter(([k, v]) => !same(v, then[k])));
  const { policies, ...rest } = body;
  const changed = pick(policies, opened.policies);
  return { ...pick(rest, opened), ...(Object.keys(changed).length ? { policies: changed } : {}) };
}

function roomForm(room, floorList) {
  const longest = state.config.rules.maxDurationMinutes;
  const floorsOf = (building) => floorList.filter((f) => f.buildingId === building).map((f) => [String(f.id), `${f.id} · ${f.name}`]);
  const p = room ? room.policies : { requiresApproval: false, bufferMinutes: 0, checkInRequired: true, maxDurationMinutes: longest };
  const fields = [
    ...(room ? [] : [{ name: 'id', label: t('admin.roomId'), value: 'R-', required: true, testid: 'room-id' },
      { name: 'buildingId', label: t('building'), type: 'select', value: 'B-HQ', options: state.buildings.map((b) => [b.id, b.name]), testid: 'room-building' }]),
    { name: 'name', label: t('admin.name'), value: room ? room.name : '', required: true, testid: 'room-name' },
    { name: 'floor', label: t('admin.floor'), type: 'select', value: room ? String(room.floor) : '', options: floorsOf(room ? room.buildingId : 'B-HQ'), testid: 'room-floor' },
    { name: 'capacity', label: t('seats'), type: 'number', value: room ? room.capacity : 4, min: 1, testid: 'room-capacity' },
    { name: 'sizeM2', label: t('admin.size'), type: 'number', value: room ? room.sizeM2 : '', min: 1, max: 5000, testid: 'room-size' },
    { name: 'notes', label: t('admin.notes'), type: 'textarea', value: room ? room.notes : '', max: 500, testid: 'room-notes-field' },
    { name: 'bookable', label: t('admin.bookable'), type: 'checkbox', value: room ? room.bookable : true, testid: 'room-bookable', help: t('admin.bookableHelp') },
    { name: 'offDate', labelKey: 'admin.offDate', type: 'date', value: room?.offLimitsFrom ? room.offLimitsFrom.slice(0, 10) : '', testid: 'room-off-date' },
    { name: 'offTime', label: t('admin.offTime'), type: 'time', value: room?.offLimitsFrom ? room.offLimitsFrom.slice(11) : '', testid: 'room-off-time', help: t('admin.offHelp') },
    { name: 'activeFrom', labelKey: 'admin.activeFrom', type: 'date', value: room ? room.activeFrom : '', testid: 'room-active-from' },
    { name: 'activeTo', labelKey: 'admin.activeTo', type: 'date', value: room ? room.activeTo : '', testid: 'room-active-to', help: t('admin.activeHelp') },
    { name: 'equipment', label: t('equipment'), type: 'multiselect', value: room ? room.equipment : [], options: EQUIPMENT.map((e) => [e, t(`eq.${e}`)]), testid: 'room-equipment' },
    { name: 'accessibility', label: t('accessibility'), type: 'multiselect', value: room ? room.accessibility : [], options: ACCESS.map((e) => [e, t(`acc.${e}`)]), testid: 'room-accessibility' },
    { name: 'requiresApproval', label: t('admin.approval'), type: 'checkbox', value: p.requiresApproval, testid: 'room-approval' },
    { name: 'checkInRequired', label: t('admin.checkIn'), type: 'checkbox', value: p.checkInRequired, testid: 'room-checkin' },
    { name: 'bufferMinutes', label: t('admin.buffer'), type: 'number', value: p.bufferMinutes, min: 0, max: 60, testid: 'room-buffer' },
    { name: 'maxDurationMinutes', label: t('admin.maxDurationLabel'), type: 'select', value: String(p.maxDurationMinutes), testid: 'room-max',
      options: Array.from({ length: longest / 15 }, (_, i) => String((i + 1) * 15)).map((m) => [m, durationText(Number(m))]) },
  ];
  const submit = async (values, agreed = {}) => {
    const offDate = values.offDate || (values.offTime && state.config.today);                    // only a time: today
    const off = values.bookable || !offDate ? null : `${offDate}T${values.offTime || '00:00'}`;      // ROOM-11; empty: now
    const body = { name: values.name, floor: Number(values.floor), activeFrom: values.activeFrom || null, activeTo: values.activeTo || null, bookable: values.bookable, offLimitsFrom: off, capacity: values.capacity, sizeM2: values.sizeM2, notes: values.notes, equipment: values.equipment, accessibility: values.accessibility,
      policies: { requiresApproval: values.requiresApproval, checkInRequired: values.checkInRequired, bufferMinutes: values.bufferMinutes, maxDurationMinutes: Number(values.maxDurationMinutes) } };
    let done = t('saved');
    if (room) {
      const changes = changedOnly(body, room);
      if (changes.bookable === false) changes.offLimitsFrom = off;      // null means now, whatever somebody else has set meanwhile
      if (!values.bookable && ('bookable' in changes || 'offLimitsFrom' in changes) && !agreed.off) {      // ROOM-11: bookings move, so ask first
        const from = off ? t('admin.offFromMoment', { when: `${toDisplayDate(off.slice(0, 10))} ${off.slice(11)}` }) : t('admin.offFromNow');
        return await confirmDialog(t('admin.offConfirm', { from }), t('admin.proceed'), 'off-confirm') ? submit(values, { off: true }) : false;
      }
      const query = new URLSearchParams(agreed);
      query.delete('off');
      try {
        const { data } = Object.keys(changes).length ? await api('PATCH', `/rooms/${encodeURIComponent(room.id)}?${query}`, changes) : { data: null };
        if (data && data.movedBookings.length + data.cancelledBookings.length) done = t('admin.roomEmptied', { moved: data.movedBookings.length, n: data.cancelledBookings.length });
      } catch (error) {
        if (error.code === 'CAPACITY_BELOW_BOOKINGS' && await confirmDialog(error.message, t('admin.proceed'), 'capacity-confirm')) return submit(values, { ...agreed, confirm: true });
        if (error.code === 'BOOKINGS_OUTSIDE_DATES') {      // ROOM-10: which bookings, before anything is cancelled
          const list = error.details.map((b) => `${formatDay(b.date)} ${b.start}–${b.end}`).join(', ');
          if (await confirmDialog(t('admin.outsideDates', { n: error.details.length, list }), t('admin.outsideDatesConfirm'), 'dates-confirm')) return submit(values, { ...agreed, cancelOutside: true });
        }
        throw error;
      }
    } else {
      await api('POST', '/rooms', { ...body, id: values.id, buildingId: values.buildingId });
    }
    toast(done);
    rooms();
    return false;
  };
  const form = openForm({ title: room ? t('admin.editRoom', { name: room.name }) : t('admin.newRoom'), testid: 'room-dialog', submitLabel: t('save'), fields, onSubmit: (v) => submit(v) });
  // When it goes off limits matters only while the room is not available for booking.
  const showOff = () => {
    for (const name of ['offDate', 'offTime']) {
      for (const el of [form.querySelector(`label[for="f-${name}"]`), form.elements[name], form.querySelector(`#f-${name}-help`)]) if (el) el.hidden = form.elements.bookable.checked;
    }
  };
  form.elements.bookable.addEventListener('change', showOff);
  showOff();
  // A new room: the floors to choose from are those of the chosen building.
  form.elements.buildingId?.addEventListener('change', (event) => {
    form.elements.floor.innerHTML = floorsOf(event.target.value).map(([v, label]) => `<option value="${esc(v)}">${esc(label)}</option>`).join('');
  });
}

function maintenanceForm(roomId) {
  openForm({ title: t('admin.maintenanceFor', { room: state.rooms.find((r) => r.id === roomId).name }), testid: 'maintenance-dialog', submitLabel: t('save'),
    fields: [{ name: 'date', label: t('date'), type: 'date', value: state.config.today, required: true, testid: 'maint-date' },
      { name: 'start', label: t('from'), type: 'time', value: '12:00', testid: 'maint-start' },
      { name: 'end', label: t('to'), type: 'time', value: '14:00', testid: 'maint-end' },
      { name: 'reason', label: t('admin.reason'), required: true, testid: 'maint-reason' },
      { name: 'cancelOverlapping', label: t('admin.cancelOverlapping'), type: 'checkbox', value: false, testid: 'maint-cancel' }],
    onSubmit: async (v) => {
      const { data } = await api('POST', `/rooms/${encodeURIComponent(roomId)}/maintenance${v.cancelOverlapping ? '?cancelOverlapping=true' : ''}`,
        { date: v.date, start: v.start, end: v.end, reason: v.reason });
      toast(t('admin.maintenanceAdded', { kept: data.overlappingBookings.length - data.cancelledBookings.length, cancelled: data.cancelledBookings.length }));
    } });
}

// ---------- closures ----------
async function closures() {
  const body = $('#admin-body');
  const { data } = await api('GET', '/closures');
  if (!body.isConnected) return;
  adminList(body, {
    name: 'closure', items: data.closures, text: (c) => `${c.name} ${buildingById(c.buildingId).name}`, create: { label: t('admin.newClosure'), testid: 'new-closure', open: closureForm },
    filters: [buildingFilter(), { name: 'past', label: t('admin.showPast'), keep: (c, v) => v || c.date >= state.config.today }],
    columns: { caption: 'admin.closures', heads: [t('date'), t('building'), t('admin.name'), t('when')] },
    row: (c) => `<tr data-testid="closure-row"><td data-label="${esc(t('date'))}">${esc(formatDay(c.date))} ${esc(c.date.slice(0, 4))}</td>
      <td data-label="${esc(t('building'))}">${esc(buildingById(c.buildingId).name)}</td><td data-label="${esc(t('admin.name'))}">${esc(c.name)}</td>
      <td data-label="${esc(t('when'))}">${esc(c.wholeDay ? t('admin.wholeDay') : `${c.start}–${c.end}`)}</td>
      <td><button type="button" class="danger" data-delete="${esc(c.id)}" data-testid="delete-closure">${esc(t('delete'))}</button></td></tr>`,
    act: async (button) => { await api('DELETE', `/closures/${encodeURIComponent(button.delete)}`); await closures(); },
  });
}

function closureForm() {
  const submit = async (v, confirm) => {
    const body = { name: v.name, date: v.date };
    if (!v.wholeDay) Object.assign(body, { start: v.start, end: v.end });
    try {
      const { data } = await api('POST', `/buildings/${encodeURIComponent(v.buildingId)}/closures${confirm ? '?confirm=true' : ''}`, body);
      toast(t('admin.closureAdded', { n: data.cancelledBookings.length }));
      closures();
    } catch (error) {
      if (error.code === 'CLOSURE_AFFECTS_BOOKINGS' && await confirmDialog(error.message, t('admin.cancelThem'), 'closure-confirm')) return submit(v, true);
      throw error;
    }
    return false;
  };
  openForm({ title: t('admin.newClosure'), testid: 'closure-dialog', submitLabel: t('save'),
    fields: [{ name: 'buildingId', label: t('building'), type: 'select', value: 'B-HQ', options: state.buildings.map((b) => [b.id, b.name]), testid: 'closure-building' },
      { name: 'name', label: t('admin.name'), required: true, testid: 'closure-name' },
      { name: 'date', label: t('date'), type: 'date', value: state.config.today, required: true, testid: 'closure-date' },
      { name: 'wholeDay', label: t('admin.wholeDay'), type: 'checkbox', value: true, testid: 'closure-whole-day' },
      { name: 'start', label: t('from'), type: 'time', value: '09:00', testid: 'closure-start' },
      { name: 'end', label: t('to'), type: 'time', value: '10:00', testid: 'closure-end' }],
    onSubmit: (v) => submit(v, false) });
}

// ---------- everyone's waitlist (BR-25) ----------
async function waitlist() {
  const body = $('#admin-body');
  const items = await allPages('/waitlist', 'entries');
  if (!body.isConnected) return;
  const people = state.directory.filter((u) => u.canBook).map((u) => [u.id, u.displayName]);
  const slotFields = (e) => [
    { name: 'date', label: t('date'), type: 'date', value: e ? e.date : state.config.today, required: true, testid: 'wait-date' },
    { name: 'start', label: t('from'), type: 'select', value: e ? e.start : '09:00', options: timeOptions().slice(0, -1).map((v) => [v, v]), testid: 'wait-start' },
    { name: 'end', label: t('to'), type: 'select', value: e ? e.end : '10:00', options: timeOptions().slice(1).map((v) => [v, v]), testid: 'wait-end' },
    { name: 'userId', label: t('waitlist.contact'), type: 'select', value: e ? e.userId : state.user.id, options: people, testid: 'wait-contact' }];
  const waitForm = (e) => openForm({ title: e ? t('admin.editWait', { room: e.roomName }) : t('admin.newWait'), testid: 'wait-dialog', submitLabel: t('save'),
    fields: [...(e ? [] : [{ name: 'roomId', label: t('room'), type: 'select', value: state.rooms[0].id, options: state.rooms.filter((r) => r.active).map((r) => [r.id, r.name]), testid: 'wait-room' }]), ...slotFields(e)],
    onSubmit: async (values) => {
      if (e) await api('PATCH', `/waitlist/${encodeURIComponent(e.id)}`, values);
      else await api('POST', '/waitlist', values);
      toast(t('saved'));
      await waitlist();
    } });
  adminList(body, {
    name: 'wait', items, text: (e) => `${e.roomName} ${e.contactName}`, create: { label: t('admin.newWait'), testid: 'new-wait', open: () => waitForm() },
    filters: [buildingFilter(), { name: 'contact', label: t('waitlist.contact'), options: people, keep: (e, v) => !v || e.userId === v },
      { name: 'finished', label: t('admin.showFinished'), keep: (e, v) => v || ['waiting', 'offered'].includes(e.status) }],
    columns: { caption: 'admin.waitlist', heads: [t('room'), t('date'), t('when'), t('waitlist.contact'), t('status')] },
    row: (e) => `<tr data-testid="wait-row" data-entry-id="${esc(e.id)}"><td data-label="${esc(t('room'))}">${esc(e.roomName)}</td>
      <td data-label="${esc(t('date'))}">${esc(formatDay(e.date))}</td><td data-label="${esc(t('when'))}">${esc(`${e.start}–${e.end}`)}</td>
      <td data-label="${esc(t('waitlist.contact'))}">${esc(e.contactName)}</td><td data-label="${esc(t('status'))}">${statusBadge(e.status)}</td>
      <td class="actions-cell">${e.status === 'waiting' ? `<button type="button" data-edit="${esc(e.id)}" data-testid="edit-wait">${esc(t('change'))}</button>` : ''}
        ${['waiting', 'offered'].includes(e.status) ? `<button type="button" class="danger" data-remove="${esc(e.id)}" data-testid="remove-wait">${esc(t('admin.remove'))}</button>` : ''}</td></tr>`,
    act: async ({ edit, remove }) => {
      const entry = items.find((e) => e.id === (edit || remove));
      if (edit) { waitForm(entry); return; }
      if (await confirmDialog(t('admin.removeWaitConfirm', { name: entry.contactName, room: entry.roomName }), t('admin.remove'), 'remove-wait-confirm')) {
        await api('DELETE', `/waitlist/${encodeURIComponent(remove)}`);
        await waitlist();
      }
    },
  });
}

// ---------- users ----------
async function users() {
  const body = $('#admin-body');
  const items = await allPages('/users', 'users');
  if (!body.isConnected) return;
  adminList(body, {
    name: 'user', items, text: (u) => `${u.displayName} ${u.username}`, create: { label: t('admin.newUser'), testid: 'new-user', open: () => userForm() },
    filters: [{ name: 'role', label: t('admin.role'), options: ROLES.map((r) => [r, t(`role.${r}`)]), keep: (u, v) => !v || u.role === v }, activeFilter(t('inactive'))],
    columns: { caption: 'admin.users', heads: [t('admin.username'), t('admin.name'), t('admin.role'), t('admin.permissions'), t('admin.assistants'), t('admin.lastSignIn'), t('status')] },
    row: (u) => `<tr data-testid="user-row" data-user-id="${esc(u.id)}"><td data-label="${esc(t('admin.username'))}">${esc(u.username)}</td><td data-label="${esc(t('admin.name'))}">${esc(u.displayName)}</td>
      <td data-label="${esc(t('admin.role'))}">${esc(t(`role.${u.role}`))}</td>
      <td data-label="${esc(t('admin.permissions'))}" class="muted" data-testid="user-permissions-cell">${esc(u.role === 'admin' ? t('admin.allPermissions') : u.permissions.map((p) => t(`permission.${p}`)).join(', '))}</td><td data-label="${esc(t('admin.assistants'))}">${esc(u.delegates.map((d) => d.displayName).join(', '))}</td>
      <td data-label="${esc(t('admin.lastSignIn'))}" data-testid="user-last-sign-in">${esc(u.lastSignInAt ? formatStamp(u.lastSignInAt) : t('admin.never'))}</td>
      <td data-label="${esc(t('status'))}">${activeBadge(u.active, t('inactive'))}${u.lockedUntil ? ` <span class="badge busy" data-testid="user-locked">${esc(t('admin.lockedUntil', { time: formatStamp(u.lockedUntil) }))}</span>` : ''}</td>
      <td><button type="button" data-edit="${esc(u.id)}" data-testid="edit-user">${esc(t('change'))}</button></td></tr>`,
    act: async ({ edit }) => userForm(items.find((u) => u.id === edit), items),
  });
  const admins = items.filter((u) => u.role === 'admin' && u.active).map((u) => u.displayName).join(', ');
  body.insertAdjacentHTML('afterbegin', `<p data-testid="admins-line">${esc(t('admin.whoIsAdmin'))} <strong>${esc(admins)}</strong>. <span class="muted">${esc(t('admin.whoIsAdminHelp'))}</span></p>`);
}

/** AUTH-09: one account. What the role brings, single permissions, who may book in this person's name, a new password. */
function userForm(user, items = []) {
  const single = (role) => ['employee', 'assistant'].includes(role);               // only they can be given single permissions
  const self = user && user.id === state.user.id;                                  // nobody removes themself, so it is not offered
  const helpers = items.filter((u) => user && u.id !== user.id && u.active && u.role === 'assistant').map((u) => [u.id, u.displayName]);
  const roleField = { name: 'role', label: t('admin.role'), type: 'select', value: user ? user.role : 'employee', options: ROLES.map((r) => [r, t(`role.${r}`)]), testid: 'user-role', help: ' ' };
  const fields = user ? [
    { name: 'displayName', label: t('admin.name'), value: user.displayName, required: true, testid: 'user-name' }, roleField,
    { name: 'permissions', label: t('admin.permissions'), type: 'multiselect', value: single(user.role) ? user.permissions : [], options: PERMISSIONS.map((p) => [p, t(`permission.${p}`)]), testid: 'user-permissions', help: t('admin.permissionsHelp') },
    { name: 'delegates', label: t('admin.bookFor', { name: user.displayName }), type: 'multiselect', value: user.delegates.map((d) => d.id), options: helpers, testid: 'user-delegates', help: t('admin.bookForHelp', { name: user.displayName }) },
    ...(self ? [] : [{ name: 'password', label: t('admin.newPassword'), type: 'password', testid: 'user-new-password', help: t('admin.newPasswordHelp'), autocomplete: 'new-password' }]),
    ...(self ? [] : [{ name: 'active', label: t('active'), type: 'checkbox', value: user.active, testid: 'user-active', help: t('admin.deactivateUserHelp') }]),
  ] : [
    { name: 'username', label: t('admin.username'), required: true, testid: 'user-username' },
    { name: 'displayName', label: t('admin.name'), required: true, testid: 'user-name' }, roleField,
    { name: 'password', label: t('password'), type: 'password', required: true, testid: 'user-password', help: t('admin.passwordHelp'), autocomplete: 'new-password' },
  ];
  /** What saving would do that is hard to take back; each is asked about once. */
  const warnings = (v) => {
    const name = v.displayName;
    if (user && !self && user.active && !v.active) return [t('admin.confirmLeave', { name })];
    return [v.role === 'admin' && (!user || user.role !== 'admin') ? t('admin.confirmMakeAdmin', { name }) : '',
      user && user.role === 'admin' && v.role !== 'admin' ? t('admin.confirmEndAdmin', { name, role: t(`role.${v.role}`) }) : '',
      user && v.password ? t('admin.confirmPassword', { name }) : ''].filter(Boolean);
  };
  const form = openForm({ title: user ? t('admin.editUser', { name: user.username }) : t('admin.newUser'), testid: 'user-dialog', submitLabel: t('save'), fields,
    onSubmit: async (v) => {
      if (user && !v.password) delete v.password;
      if (user && !single(v.role)) delete v.permissions;                           // the role says it all
      if (v.role === 'auditor') delete v.delegates;                                // nobody books for an auditor (AUTH-09)
      const ask = warnings(v);
      if (ask.length && !await confirmDialog(ask.join(' '), t('admin.proceed'), 'user-confirm')) return false;
      let data;
      try { ({ data } = await api(user ? 'PATCH' : 'POST', user ? `/users/${encodeURIComponent(user.id)}` : '/users', v)); } catch (error) {
        if (!ask.length) throw error;                                              // the form is still open and shows it
        showError('#admin-error', error);                                          // the question took its place
        return false;
      }
      toast(user && data.cancelledBookings.length ? t('admin.userDeactivated', { n: data.cancelledBookings.length }) : t('saved'));
      state.directory = (await api('GET', '/users/directory')).data.users;
      users();
      return false;
    } });
  form.elements.role.disabled = !!self;
  const follow = () => {
    const role = form.elements.role.value;
    $('#f-role-help').textContent = t(self ? 'admin.ownRole' : `roleHelp.${role}`);
    for (const id of ['#f-permissions', '#f-permissions-help']) if ($(id)) $(id).hidden = !single(role);
    for (const id of ['#f-delegates', '#f-delegates-help']) if ($(id)) $(id).hidden = role === 'auditor';
  };
  form.elements.role.addEventListener('change', follow);
  follow();
}

// ---------- configuration (CONF-01, CONF-02) ----------
const RULES = ['maxDurationMinutes', 'horizonDays', 'approvalAbove', 'quotaActiveBookings', 'quotaDailyMinutes'];
const WEEK = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];

async function settings() {
  const body = $('#admin-body');
  const { data } = await api('GET', '/settings');
  if (!body.isConnected) return;
  body.innerHTML = `<section class="panel" aria-labelledby="rules-h"><h3 id="rules-h">${esc(t('conf.rules'))}</h3><p class="muted">${esc(t('conf.rulesHelp'))}</p>
      <form data-testid="rules-form" novalidate>${RULES.map((r) => { const l = data.limits[r]; return `<div class="rule" data-testid="rule-row"><label for="rule-${r}">${esc(t(`conf.${r}`))}</label>
        <input type="number" id="rule-${r}" name="${r}" min="${l.min}" max="${l.max}" step="${l.step}" value="${data.rules[r]}" required aria-required="true" aria-describedby="rule-${r}-d" data-testid="rule-${r}">
        <small class="muted" id="rule-${r}-d">${esc(t('conf.default', { value: data.defaults[r], min: l.min, max: l.max }))}</small></div>`; }).join('')}
        <p class="error" role="alert" id="rules-error" data-testid="rules-error"></p>
        <div class="actions"><button type="button" data-testid="rules-reset">${esc(t('conf.reset'))}</button><button type="submit" class="primary" data-testid="rules-save">${esc(t('save'))}</button></div></form></section>
    <section class="panel" aria-labelledby="buildings-h"><h3 id="buildings-h">${esc(t('conf.buildings'))}</h3>
      <table class="list" data-testid="building-list"><caption class="sr-only">${esc(t('conf.buildings'))}</caption><thead><tr><th scope="col">${esc(t('admin.name'))}</th><th scope="col">${esc(t('conf.address'))}</th>
        <th scope="col">${esc(t('conf.hours'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead><tbody>${state.buildings.map((b) => `<tr data-testid="building-row" data-building-id="${esc(b.id)}">
        <td data-label="${esc(t('admin.name'))}">${esc(b.name)}</td><td data-label="${esc(t('conf.address'))}">${esc(b.address)}</td><td data-label="${esc(t('conf.hours'))}">${esc(hoursText(b.openingHours))}</td>
        <td><button type="button" data-building="${esc(b.id)}" data-testid="edit-building">${esc(t('change'))}</button></td></tr>`).join('')}</tbody></table></section>`;
  const form = $('form', body);
  const save = async (values) => {
    showError('#rules-error');
    try {
      await api('PATCH', '/settings', values);
      applyConfig((await api('GET', '/config')).data);                    // the other pages follow at once
      toast(t('saved'));
      await settings();
    } catch (error) { showError('#rules-error', error); }
  };
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    save(Object.fromEntries(RULES.map((r) => [r, form.elements[r].value === '' ? '' : Number(form.elements[r].value)])));
  });
  $('[data-testid="rules-reset"]', body).addEventListener('click', async () => {
    if (await confirmDialog(t('conf.resetConfirm'), t('conf.reset'), 'rules-reset-confirm')) await save(Object.fromEntries(RULES.map((r) => [r, null])));
  });
  $('[data-testid="building-list"]', body).addEventListener('click', (event) => {
    const id = event.target.closest('button')?.dataset.building;
    if (id) buildingForm(buildingById(id));
  });
}

/** "Mon–Fri 07:00–21:30": days next to each other with the same hours are taken together. */
function hoursText(hours) {
  const parts = [];
  for (const day of WEEK) {
    const span = hours[day] ? hours[day].join('–') : null;
    const last = parts.at(-1);
    if (last && last.span === span) last.to = day;
    else parts.push({ from: day, to: day, span });
  }
  return parts.filter((p) => p.span).map((p) => `${t(`day.${p.from}`)}${p.to === p.from ? '' : `–${t(`day.${p.to}`)}`} ${p.span}`).join(', ') || t('schedule.closed');
}

function buildingForm(building) {
  const times = timeOptions('00:00', '23:45').map((v) => [v, v]);
  const fields = [{ name: 'name', label: t('admin.name'), value: building.name, required: true, testid: 'building-name' },
    { name: 'address', label: t('conf.address'), value: building.address, required: true, testid: 'building-address' },
    ...WEEK.flatMap((d) => [
      { name: `${d}Open`, label: `${t(`day.${d}`)}: ${t('conf.opens')}`, type: 'select', value: building.openingHours[d] ? building.openingHours[d][0] : '', options: [['', t('conf.closed')], ...times], testid: `hours-${d}-open` },
      { name: `${d}Close`, label: `${t(`day.${d}`)}: ${t('conf.closes')}`, type: 'select', value: building.openingHours[d] ? building.openingHours[d][1] : '', options: [['', t('conf.closed')], ...times], testid: `hours-${d}-close` }])];
  const submit = async (v, agreed = '') => {
    const openingHours = Object.fromEntries(WEEK.map((d) => [d, v[`${d}Open`] || v[`${d}Close`] ? [v[`${d}Open`], v[`${d}Close`]] : null]));
    try { await api('PATCH', `/buildings/${encodeURIComponent(building.id)}${agreed}`, { name: v.name, address: v.address, openingHours }); } catch (error) {
      if (error.code === 'BOOKINGS_OUTSIDE_HOURS') {
        const list = error.details.map((b) => `${formatDay(b.date)} ${b.start}–${b.end}`).join(', ');
        if (await confirmDialog(t('conf.outsideHours', { n: error.details.length, list }), t('admin.outsideDatesConfirm'), 'hours-confirm')) return submit(v, '?cancelOutside=true');
      }
      throw error;
    }
    applyConfig((await api('GET', '/config')).data);
    toast(t('saved'));
    await settings();
    return false;
  };
  openForm({ title: t('admin.editRoom', { name: building.name }), testid: 'building-dialog', submitLabel: t('save'), fields, onSubmit: (v) => submit(v) });
}
