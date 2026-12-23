// Facility admin: rooms (ROOM-04..07), maintenance (ROOM-06), closures (CLOS), users and delegation (AUTH-06).
import { $, api, buildingById, confirmDialog, esc, formatDay, openForm, showError, state, t, toast } from './core.js';

const EQUIPMENT = ['projector', 'screen', 'whiteboard', 'video', 'phone'];
const ACCESS = ['step-free', 'hearing-loop', 'adjustable-table'];
const ROLES = ['employee', 'assistant', 'admin', 'auditor'];

export function renderAdmin(main, params) {
  const section = params.get('section') || 'rooms';
  main.innerHTML = `
    <h2>${esc(t('admin.heading'))}</h2>
    <div class="segmented" role="group" aria-label="${esc(t('admin.heading'))}">
      ${['rooms', 'closures', 'users'].map((s) => `<a href="#/admin?section=${s}" ${s === section ? 'aria-current="page"' : ''} data-testid="admin-${s}">${esc(t(`admin.${s}`))}</a>`).join('')}
    </div>
    <p class="error" role="alert" id="admin-error" data-testid="admin-error"></p>
    <div id="admin-body"></div>`;
  ({ rooms, closures, users })[section]().catch((error) => showError('#admin-error', error));
}

async function refreshRooms() {
  state.rooms = (await api('GET', '/rooms?includeInactive=true')).data.rooms;
}

// ---------- rooms ----------
async function rooms() {
  await refreshRooms();
  const body = $('#admin-body');
  body.innerHTML = `<p><button type="button" class="primary" id="new-room" data-testid="new-room">${esc(t('admin.newRoom'))}</button></p>
    <table class="list" data-testid="admin-room-list"><caption class="sr-only">${esc(t('admin.rooms'))}</caption>
    <thead><tr><th scope="col">${esc(t('room'))}</th><th scope="col">${esc(t('building'))}</th><th scope="col">${esc(t('seats'))}</th><th scope="col">${esc(t('admin.policies'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
    <tbody>${state.rooms.map((r) => `<tr data-testid="admin-room-row" data-room-id="${esc(r.id)}">
      <td data-label="${esc(t('room'))}">${esc(r.name)} <span class="muted">${esc(r.id)}</span></td><td data-label="${esc(t('building'))}">${esc(r.buildingName)}, ${esc(t('floor'))} ${r.floor}</td><td data-label="${esc(t('seats'))}">${r.capacity}</td>
      <td data-label="${esc(t('admin.policies'))}" class="muted">${esc(policyText(r.policies))}</td>
      <td data-label="${esc(t('status'))}">${r.active ? `<span class="badge free">${esc(t('active'))}</span>` : `<span class="badge busy">${esc(t('inactive'))}</span>`}</td>
      <td class="actions-cell"><button type="button" data-edit="${esc(r.id)}" data-testid="edit-room">${esc(t('change'))}</button>
        <button type="button" data-maint="${esc(r.id)}" data-testid="add-maintenance">${esc(t('admin.maintenance'))}</button>
        ${r.active ? `<button type="button" class="danger" data-off="${esc(r.id)}" data-testid="deactivate-room">${esc(t('admin.deactivate'))}</button>`
          : `<button type="button" data-on="${esc(r.id)}" data-testid="activate-room">${esc(t('admin.activate'))}</button>`}</td></tr>`).join('')}</tbody></table>`;
  $('#new-room').addEventListener('click', () => roomForm());
  body.querySelector('tbody').addEventListener('click', async (event) => {
    const { edit, maint, off, on } = event.target.dataset;
    try {
      if (edit) roomForm(state.rooms.find((r) => r.id === edit));
      if (maint) maintenanceForm(maint);
      if (off && await confirmDialog(t('admin.deactivateConfirm'), t('admin.deactivate'), 'deactivate-confirm')) {
        const { data } = await api('POST', `/rooms/${encodeURIComponent(off)}/deactivate`);
        toast(t('admin.deactivated', { n: data.cancelledBookings.length }));
        rooms();
      }
      if (on) { await api('POST', `/rooms/${encodeURIComponent(on)}/activate`); rooms(); }
    } catch (error) { showError('#admin-error', error); }
  });
}

function policyText(p) {
  return [p.requiresApproval ? t('admin.approval') : '', p.bufferMinutes ? t('booking.buffer', { m: p.bufferMinutes }) : '',
    p.checkInRequired ? '' : t('admin.noCheckIn'), p.allowedRoles ? t('admin.onlyRoles', { roles: p.allowedRoles.join(', ') }) : '',
    p.maxDurationMinutes !== 240 ? t('admin.maxDuration', { m: p.maxDurationMinutes }) : ''].filter(Boolean).join(' · ');
}

function roomForm(room) {
  const p = room ? room.policies : { requiresApproval: false, bufferMinutes: 0, checkInRequired: true, maxDurationMinutes: 240 };
  const fields = [
    ...(room ? [] : [{ name: 'id', label: t('admin.roomId'), value: 'R-', required: true, testid: 'room-id' },
      { name: 'buildingId', label: t('building'), type: 'select', value: 'B-HQ', options: state.buildings.map((b) => [b.id, b.name]), testid: 'room-building' }]),
    { name: 'name', label: t('admin.name'), value: room ? room.name : '', required: true, testid: 'room-name' },
    { name: 'floor', label: t('floor'), type: 'number', value: room ? room.floor : 0, testid: 'room-floor' },
    { name: 'capacity', label: t('seats'), type: 'number', value: room ? room.capacity : 4, min: 1, testid: 'room-capacity' },
    { name: 'equipment', label: t('equipment'), type: 'multiselect', value: room ? room.equipment : [], options: EQUIPMENT.map((e) => [e, t(`eq.${e}`)]), testid: 'room-equipment' },
    { name: 'accessibility', label: t('accessibility'), type: 'multiselect', value: room ? room.accessibility : [], options: ACCESS.map((e) => [e, t(`acc.${e}`)]), testid: 'room-accessibility' },
    { name: 'requiresApproval', label: t('admin.approval'), type: 'checkbox', value: p.requiresApproval, testid: 'room-approval' },
    { name: 'checkInRequired', label: t('admin.checkIn'), type: 'checkbox', value: p.checkInRequired, testid: 'room-checkin' },
    { name: 'bufferMinutes', label: t('admin.buffer'), type: 'number', value: p.bufferMinutes, min: 0, max: 60, testid: 'room-buffer' },
    { name: 'maxDurationMinutes', label: t('admin.maxDurationLabel'), type: 'number', value: p.maxDurationMinutes, min: 15, max: 480, testid: 'room-max' },
  ];
  const submit = async (values, confirm = false) => {
    const body = { name: values.name, floor: values.floor, capacity: values.capacity, equipment: values.equipment, accessibility: values.accessibility,
      policies: { requiresApproval: values.requiresApproval, checkInRequired: values.checkInRequired, bufferMinutes: values.bufferMinutes, maxDurationMinutes: values.maxDurationMinutes } };
    if (room) {
      try { await api('PATCH', `/rooms/${encodeURIComponent(room.id)}${confirm ? '?confirm=true' : ''}`, body); } catch (error) {
        if (error.code === 'CAPACITY_BELOW_BOOKINGS' && await confirmDialog(error.message, t('admin.proceed'), 'capacity-confirm')) return submit(values, true);
        throw error;
      }
    } else {
      await api('POST', '/rooms', { ...body, id: values.id, buildingId: values.buildingId });
    }
    toast(t('saved'));
    rooms();
    return false;
  };
  openForm({ title: room ? t('admin.editRoom', { name: room.name }) : t('admin.newRoom'), testid: 'room-dialog', submitLabel: t('save'), fields, onSubmit: (v) => submit(v) });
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
  const today = state.config.today;
  const { data } = await api('GET', `/closures?from=${today}`);
  const body = $('#admin-body');
  body.innerHTML = `<p><button type="button" class="primary" id="new-closure" data-testid="new-closure">${esc(t('admin.newClosure'))}</button></p>
    <table class="list" data-testid="closure-list"><caption class="sr-only">${esc(t('admin.closures'))}</caption>
    <thead><tr><th scope="col">${esc(t('date'))}</th><th scope="col">${esc(t('building'))}</th><th scope="col">${esc(t('admin.name'))}</th><th scope="col">${esc(t('when'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
    <tbody>${data.closures.map((c) => `<tr data-testid="closure-row"><td data-label="${esc(t('date'))}">${esc(formatDay(c.date))} ${esc(c.date.slice(0, 4))}</td><td data-label="${esc(t('building'))}">${esc(buildingById(c.buildingId).name)}</td><td data-label="${esc(t('admin.name'))}">${esc(c.name)}</td>
      <td data-label="${esc(t('when'))}">${esc(c.wholeDay ? t('admin.wholeDay') : `${c.start}–${c.end}`)}</td>
      <td><button type="button" class="danger" data-delete="${esc(c.id)}" data-testid="delete-closure">${esc(t('delete'))}</button></td></tr>`).join('')}</tbody></table>`;
  $('#new-closure').addEventListener('click', closureForm);
  body.querySelector('tbody').addEventListener('click', async (event) => {
    if (event.target.dataset.delete) { await api('DELETE', `/closures/${encodeURIComponent(event.target.dataset.delete)}`); closures(); }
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

// ---------- users ----------
async function users() {
  const { data } = await api('GET', '/users?limit=200');
  const body = $('#admin-body');
  body.innerHTML = `<p><button type="button" class="primary" id="new-user" data-testid="new-user">${esc(t('admin.newUser'))}</button></p>
    <table class="list" data-testid="user-list"><caption class="sr-only">${esc(t('admin.users'))}</caption>
    <thead><tr><th scope="col">${esc(t('admin.username'))}</th><th scope="col">${esc(t('admin.name'))}</th><th scope="col">${esc(t('admin.role'))}</th><th scope="col">${esc(t('admin.delegates'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
    <tbody>${data.users.map((u) => `<tr data-testid="user-row" data-user-id="${esc(u.id)}"><td data-label="${esc(t('admin.username'))}">${esc(u.username)}</td><td data-label="${esc(t('admin.name'))}">${esc(u.displayName)}</td><td data-label="${esc(t('admin.role'))}">${esc(t(`role.${u.role}`))}</td>
      <td data-label="${esc(t('admin.delegates'))}">${esc(u.delegates.map((d) => d.displayName).join(', '))}</td>
      <td data-label="${esc(t('status'))}">${u.active ? `<span class="badge free">${esc(t('active'))}</span>` : `<span class="badge busy">${esc(t('inactive'))}</span>`}</td>
      <td><button type="button" data-edit="${esc(u.id)}" data-testid="edit-user">${esc(t('change'))}</button></td></tr>`).join('')}</tbody></table>`;
  $('#new-user').addEventListener('click', () => userForm());
  body.querySelector('tbody').addEventListener('click', (event) => {
    if (event.target.dataset.edit) userForm(data.users.find((u) => u.id === event.target.dataset.edit));
  });
}

function userForm(user) {
  const others = state.directory.filter((u) => !user || u.id !== user.id).map((u) => [u.id, u.displayName]);
  const fields = user ? [
    { name: 'displayName', label: t('admin.name'), value: user.displayName, required: true, testid: 'user-name' },
    { name: 'role', label: t('admin.role'), type: 'select', value: user.role, options: ROLES.map((r) => [r, t(`role.${r}`)]), testid: 'user-role' },
    { name: 'delegates', label: t('admin.delegates'), type: 'multiselect', value: user.delegates.map((d) => d.id), options: others, testid: 'user-delegates', help: t('admin.delegatesHelp') },
    { name: 'active', label: t('active'), type: 'checkbox', value: user.active, testid: 'user-active', help: t('admin.deactivateUserHelp') },
  ] : [
    { name: 'username', label: t('admin.username'), required: true, testid: 'user-username' },
    { name: 'displayName', label: t('admin.name'), required: true, testid: 'user-name' },
    { name: 'role', label: t('admin.role'), type: 'select', value: 'employee', options: ROLES.map((r) => [r, t(`role.${r}`)]), testid: 'user-role' },
    { name: 'password', label: t('password'), type: 'password', required: true, testid: 'user-password', help: t('admin.passwordHelp'), autocomplete: 'new-password' },
  ];
  openForm({ title: user ? t('admin.editUser', { name: user.username }) : t('admin.newUser'), testid: 'user-dialog', submitLabel: t('save'), fields,
    onSubmit: async (v) => {
      if (user) {
        const { data } = await api('PATCH', `/users/${encodeURIComponent(user.id)}`, v);
        toast(data.cancelledBookings.length ? t('admin.userDeactivated', { n: data.cancelledBookings.length }) : t('saved'));
      } else {
        await api('POST', '/users', v);
        toast(t('saved'));
      }
      state.directory = (await api('GET', '/users/directory')).data.users;
      users();
    } });
}
