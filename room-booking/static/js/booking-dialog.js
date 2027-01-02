// Create, change, cancel and inspect bookings through dialogs.
import { $, api, buildingById, can, closeDialog, esc, formatDay, formatStamp, DAY_CLOSE, DAY_OPEN, newKey, openForm, roomById, state, t, timeOptions, toast, weekday } from './core.js';

function hoursFor(roomId, date) {
  const room = roomById(roomId);
  const building = room && buildingById(room.buildingId);
  const names = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
  const span = building && building.openingHours[names[weekday(date)]];
  return span || [DAY_OPEN, DAY_CLOSE];
}

function organizerOptions() {
  const me = [[state.user.id, `${state.user.displayName} (${t('me')})`]];
  if (can('bookings')) return me.concat(state.directory.filter((u) => u.canBook && u.id !== state.user.id).map((u) => [u.id, u.displayName]));
  return me.concat((state.user.delegators || []).map((u) => [u.id, u.displayName]));
}

const attendeeOptions = (withMe) => state.directory.filter((u) => withMe || u.id !== state.user.id).map((u) => [u.id, u.displayName]);

// REC-03: one date of a series, this and the later ones, or all still to come. Only for those who act for the organizer.
const actsFor = (id) => id === state.user.id || can('bookings') || (state.user.delegators || []).some((u) => u.id === id);
const scopeField = (booking) => (booking.seriesId && actsFor(booking.organizerId)
  ? [{ name: 'scope', label: t('series.scope'), type: 'select', value: 'one', testid: 'series-scope',
    options: [['one', t('series.one')], ['following', t('series.following')], ['all', t('series.all')]] }] : []);
const seriesUrl = (booking, scope, path = '') => `/series/${encodeURIComponent(booking.seriesId)}${path}?${new URLSearchParams({ scope, fromBookingId: booking.id })}`;

export function openBookingDialog({ roomId, date, start, end, people = 1, onDone }) {
  const room = roomById(roomId);
  const [open, close] = hoursFor(roomId, date);
  const requestKey = newKey();       // one key per dialog: a double submit replays instead of double-booking
  const organizers = organizerOptions();
  const fields = [
    { name: 'title', label: t('booking.title'), required: true, maxlength: 80, testid: 'book-meeting-title' },
    { name: 'date', label: t('date'), type: 'date', value: date, required: true, testid: 'book-date' },
    { name: 'start', label: t('from'), type: 'select', value: start, options: timeOptions(open, close).slice(0, -1).map((v) => [v, v]), testid: 'book-start' },
    { name: 'end', label: t('to'), type: 'select', value: end, options: timeOptions(open, close).slice(1).map((v) => [v, v]), testid: 'book-end' },
    { name: 'attendeeCount', label: t('booking.people'), type: 'number', value: people, min: 1, max: room.capacity, required: true, testid: 'book-attendees' },
    { name: 'attendees', label: t('booking.invite'), type: 'multiselect', value: [], options: attendeeOptions(organizers.length > 1), testid: 'book-invitees', help: t('booking.inviteHelp') },
    { name: 'private', label: t('booking.private'), type: 'checkbox', value: false, testid: 'book-private' },
  ];
  if (organizers.length > 1) fields.push({ name: 'organizerId', label: t('booking.organizer'), type: 'select', value: state.user.id, options: organizers, testid: 'book-organizer' });
  fields.push(
    { name: 'repeat', label: t('booking.repeat'), type: 'select', value: 'none', testid: 'book-repeat',
      options: [['none', t('repeat.none')], ['daily', t('repeat.daily')], ['weekly', t('repeat.weekly')]] },
    { name: 'count', label: t('booking.occurrences'), type: 'number', value: 4, min: 1, max: 52, testid: 'book-count' },
    { name: 'mode', label: t('booking.conflicts'), type: 'select', value: 'skip_conflicts', testid: 'book-mode',
      options: [['skip_conflicts', t('mode.skip')], ['all_or_nothing', t('mode.all')]] },
  );
  const policies = room.policies;
  const notes = [policies.requiresApproval ? t('booking.needsApproval') : '', policies.bufferMinutes ? t('booking.buffer', { m: policies.bufferMinutes }) : '',
    t('booking.timezone', { tz: room.timeZone })].filter(Boolean).join(' ');
  const form = openForm({
    title: t('booking.dialogTitle', { room: room.name }), intro: esc(notes), submitLabel: t('booking.confirm'), testid: 'book-dialog', fields,
    onSubmit: async (values) => {
      const body = { roomId, title: values.title, date: values.date, start: values.start, end: values.end, attendeeCount: values.attendeeCount,
        attendees: values.attendees, private: values.private, requestKey };
      if (values.organizerId && values.organizerId !== state.user.id) body.organizerId = values.organizerId;
      if (values.repeat === 'none') {
        const { data } = await api('POST', '/bookings', body);
        toast(t(data.status === 'pending' ? 'booking.createdPending' : 'booking.created', { room: room.name, start: data.start, end: data.end }));
      } else {
        const recurrence = values.repeat === 'daily' ? { frequency: 'daily', count: values.count }
          : { frequency: 'weekly', weekdays: [(weekday(values.date) + 6) % 7], count: values.count };
        const { data } = await api('POST', '/series', { ...body, recurrence, mode: values.mode });
        const waiting = data.bookings.some((b) => b.status === 'pending');
        const skipped = data.skipped.length ? ` ${t('booking.seriesSkipped', { dates: data.skipped.map((s) => `${formatDay(s.date)} (${s.message})`).join(', ') })}` : '';
        toast(t(waiting ? 'booking.seriesRequested' : 'booking.seriesCreated', { n: data.bookings.length }) + skipped);
      }
      if (onDone) onDone();
    },
  });
  const toggle = () => {
    const repeating = form.elements.repeat.value !== 'none';
    for (const name of ['count', 'mode']) {
      form.elements[name].disabled = !repeating;
      form.elements[name].previousElementSibling.classList.toggle('dim', !repeating);
    }
  };
  // BR-16: anyone but the organizer can be invited, so the list follows who that is.
  const organizer = form.elements.organizerId;
  const follow = () => {
    for (const box of form.querySelectorAll('[data-testid="book-invitees"] input')) {
      const isOrganizer = box.value === organizer.value;
      box.closest('label').hidden = isOrganizer;
      if (isOrganizer) box.checked = false;
    }
  };
  if (organizer) { organizer.addEventListener('change', follow); follow(); }
  form.elements.repeat.addEventListener('change', toggle);
  toggle();
}

export async function openEditDialog(bookingId, onDone, notice = '') {
  const { data: booking } = await api('GET', `/bookings/${encodeURIComponent(bookingId)}`);
  const room = roomById(booking.roomId) || { capacity: 50 };
  const [open, close] = hoursFor(booking.roomId, booking.date);
  const was = { title: booking.title, date: booking.date, start: booking.start, end: booking.end, attendeeCount: booking.attendeeCount,
    attendees: (booking.attendees || []).map((a) => a.id), private: booking.private };
  const asText = (value) => JSON.stringify(Array.isArray(value) ? [...value].sort() : value);
  openForm({
    title: t('edit.title'), testid: 'edit-dialog', submitLabel: t('edit.save'),
    intro: `${notice ? `<strong data-testid="edit-notice">${esc(notice)}</strong> ` : ''}${esc(t('edit.version', { v: booking.version }))}`,
    fields: [
      { name: 'title', label: t('booking.title'), value: booking.title, required: true, maxlength: 80, testid: 'edit-meeting-title' },
      { name: 'date', label: t('date'), type: 'date', value: booking.date, required: true, testid: 'edit-date' },
      { name: 'start', label: t('from'), type: 'select', value: booking.start, options: timeOptions(open, close).map((v) => [v, v]), testid: 'edit-start' },
      { name: 'end', label: t('to'), type: 'select', value: booking.end, options: timeOptions(open, close).map((v) => [v, v]), testid: 'edit-end' },
      { name: 'attendeeCount', label: t('booking.people'), type: 'number', value: booking.attendeeCount, min: 1, max: room.capacity, testid: 'edit-attendees' },
      { name: 'attendees', label: t('booking.invite'), type: 'multiselect', value: (booking.attendees || []).map((a) => a.id),
        options: state.directory.filter((u) => u.id !== booking.organizerId).map((u) => [u.id, u.displayName]), testid: 'edit-invitees' },
      { name: 'private', label: t('booking.private'), type: 'checkbox', value: booking.private, testid: 'edit-private' },
      ...scopeField(booking),
    ],
    onSubmit: async ({ scope, ...values }) => {
      try {
        if (scope && scope !== 'one') {            // only what was changed here, so each date keeps what is its own
          const changes = Object.fromEntries(Object.entries(values).filter(([k, v]) => asText(v) !== asText(was[k])));
          const { data } = await api('PATCH', seriesUrl(booking, scope), changes);
          toast(t(data.bookings.some((b) => b.status === 'pending') ? 'series.savedPending' : 'series.saved', { n: data.bookings.length }));
          if (onDone) onDone();
          return;
        }
        const { data } = await api('PATCH', `/bookings/${encodeURIComponent(bookingId)}`, values, { 'If-Match': `"${booking.version}"` });
        const again = data.status === 'pending' && booking.status === 'active';        // BR-18: the change needs a new decision
        toast(t(again ? 'edit.savedPending' : 'edit.saved', { room: data.roomName, date: formatDay(data.date), start: data.start, end: data.end }));
        if (onDone) onDone();
      } catch (error) {
        if (error.code === 'PRECONDITION_FAILED') {        // BR-19: someone else changed it; show the fresh version
          closeDialog();
          await openEditDialog(bookingId, onDone, t('edit.changedElsewhere'));
          return true;
        }
        throw error;
      }
    },
  });
}

/** BR-13: another room for the same time, such as after a booking was moved because its room went off limits (ROOM-11). */
export async function openMoveDialog(booking, onDone) {
  const { data: { rooms } } = await api('GET', `/bookings/${encodeURIComponent(booking.id)}/other-rooms`);
  const when = `${formatDay(booking.date)} ${booking.start}–${booking.end}`;
  openForm({
    title: t('move.title'), testid: 'move-dialog', submitLabel: t(rooms.length ? 'move.submit' : 'move.find'),
    intro: esc(t(rooms.length ? 'move.intro' : 'move.none', { room: booking.roomName, when })),
    fields: rooms.length ? [{ name: 'roomId', label: t('room'), type: 'select', value: rooms[0].roomId, testid: 'move-room',
      options: rooms.map((r) => [r.roomId, t(r.requiresApproval ? 'move.optionApproval' : 'move.option', { room: r.roomName, n: r.capacity })]) }] : [],
    onSubmit: async ({ roomId }) => {
      if (!rooms.length) { location.hash = '#/find'; return; }
      const { data } = await api('PATCH', `/bookings/${encodeURIComponent(booking.id)}`, { roomId }, { 'If-Match': `"${booking.version}"` });
      toast(t(data.status === 'pending' && booking.status === 'active' ? 'edit.savedPending' : 'edit.saved', { room: data.roomName, date: formatDay(data.date), start: data.start, end: data.end }));
      if (onDone) onDone();
    },
  });
}

export function openCancelDialog(booking, onDone) {
  openForm({
    title: t('cancel.title'), testid: 'cancel-dialog', submitLabel: t('cancel.confirm'),
    intro: esc(t('cancel.intro', { title: booking.title || t('private'), when: `${formatDay(booking.date)} ${booking.start}–${booking.end}` })),
    fields: [{ name: 'reason', label: t('cancel.reason'), type: 'textarea', max: 200, testid: 'cancel-reason' }, ...scopeField(booking)],
    onSubmit: async ({ reason, scope }) => {
      if (scope && scope !== 'one') {
        const { data } = await api('POST', seriesUrl(booking, scope, '/cancel'), reason ? { reason } : {});
        toast(t('series.cancelled', { n: data.bookings.length }));
        if (onDone) onDone();
        return;
      }
      await api('POST', `/bookings/${encodeURIComponent(booking.id)}/cancel`, reason ? { reason } : {}, { 'If-Match': `"${booking.version}"` });
      toast(t('cancel.done', { room: booking.roomName, date: formatDay(booking.date), start: booking.start, end: booking.end }));
      if (onDone) onDone();
    },
  });
}

export async function openHistoryDialog(bookingId) {
  const { data } = await api('GET', `/bookings/${encodeURIComponent(bookingId)}/history`);
  const rows = data.entries.map((e) => `<li data-testid="history-entry"><strong>${esc(t(`action.${e.action}`))}</strong> · ${esc(formatStamp(e.at))} · ${esc(e.actorName || e.actor)}
    ${e.after && e.before ? `<br><span class="muted">${esc(diff(e.before, e.after))}</span>` : ''}</li>`).join('');
  openForm({ title: t('history.title'), testid: 'history-dialog', fields: [], submitLabel: t('close'), wide: true,
    extra: `<ol class="history">${rows || `<li>${esc(t('history.empty'))}</li>`}</ol>`, onSubmit: async () => false });
}

/** What changed, value by value; every value when something is new or gone. */
export function diff(before, after) {
  if (!before || !after) return Object.entries(after || before || {}).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join('; ');
  // A value the server left out of the older version was private then (BR-17): show the new one alone.
  return Object.keys(after).filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]) && k !== 'version')
    .map((k) => (k in before ? `${k}: ${JSON.stringify(before[k])} → ${JSON.stringify(after[k])}` : `${k}: ${JSON.stringify(after[k])}`)).join('; ');
}

export function bookingWhen(b) {
  return `${formatDay(b.date)} ${b.start}–${b.end}`;
}

export { $ };
