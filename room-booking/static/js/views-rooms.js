// Find a room (SRCH), day view (CAL-01/02) and week view (CAL-03).
import { $, DAY_CLOSE, DAY_OPEN, dateInput, durationText, dateLabel, readDate, offLimitsText, roomDates, $$, OFFICE_TZ, addDays, api, buildingById, can, esc, formatDay, nextWorkday, openForm, renderStyled, roomById, showError, state, t, timeOptions, toMinutes, toTime, toast, weekday } from './core.js';
import { MAX_LENGTH } from './match.js';
import { openBookingDialog } from './booking-dialog.js';

const EQUIPMENT = ['projector', 'screen', 'whiteboard', 'video', 'phone'];
const ACCESS = ['step-free', 'hearing-loop', 'adjustable-table'];
const remembered = { building: 'B-HQ', date: null };

// CAL-01, BR-24: a block has room for one name, the organizer's. If somebody else made the booking, its tooltip and screen
// readers say who; the lists of bookings always do.
const madeByOther = (b) => (b.createdBy === b.organizerId ? '' : `<span class="sr-only" data-testid="schedule-booker">${esc(t('booking.bookedBy', { name: b.createdByName }))}</span>`);

function defaultDate() {
  if (!remembered.date) remembered.date = nextWorkday(state.config.today, [0, 6].includes(weekday(state.config.today)) ? 1 : 0);
  return remembered.date;
}

// VIEW-12: for today, start at the next quarter hour after office time (as the suggestions do), so the first result
// is bookable; 09:00-10:00 otherwise, and whenever the next free hour would not fit before closing.
function defaultSlot(date) {
  if (date !== state.config.today) return ['09:00', '10:00'];
  const hhmm = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: OFFICE_TZ })
    .format(new Date(state.config.now));
  const start = Math.ceil((toMinutes(hhmm) + 1) / 15) * 15;
  if (start <= toMinutes('09:00') || start + 60 > toMinutes(DAY_CLOSE)) return ['09:00', '10:00'];
  return [toTime(start), toTime(start + 60)];
}

const buildingOptions = (selected, any = false) => (any ? `<option value="">${esc(t('any'))}</option>` : '') +
  state.buildings.map((b) => `<option value="${esc(b.id)}" ${b.id === selected ? 'selected' : ''}>${esc(b.name)}</option>`).join('');

// ---------- find ----------
export function renderFind(main) {
  const date = defaultDate();
  const [slotStart, slotEnd] = defaultSlot(date);
  main.innerHTML = `
    <h2>${esc(t('find.heading'))}</h2>
    <form id="search-form" class="filters" data-testid="search-form" novalidate>
      <label>${esc(t('building'))}<select name="buildingId" data-testid="search-building">${buildingOptions(remembered.building, true)}</select></label>
      <label>${esc(t('search.room'))}<input type="search" name="q" maxlength="${MAX_LENGTH}" autocomplete="off" data-testid="search-name"></label>
      <label>${dateLabel('date')}${dateInput({ name: 'date', value: date, min: state.config.today, required: true, testid: 'search-date' })}</label>
      <label>${esc(t('from'))}<select name="start" data-testid="search-start">${timeOptions().slice(0, -1).map((v) => `<option ${v === slotStart ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label>${esc(t('to'))}<select name="end" data-testid="search-end">${timeOptions().slice(1).map((v) => `<option ${v === slotEnd ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label>${esc(t('people'))}<input type="number" name="minCapacity" min="1" value="1" data-testid="search-people"></label>
      <fieldset data-testid="search-equipment"><legend>${esc(t('equipment'))}</legend>
        ${EQUIPMENT.map((e) => `<label class="check"><input type="checkbox" name="equipment" value="${e}" data-testid="search-equipment-${e}"> ${esc(t(`eq.${e}`))}</label>`).join('')}</fieldset>
      <fieldset data-testid="search-accessibility"><legend>${esc(t('accessibility'))}</legend>
        ${ACCESS.map((e) => `<label class="check"><input type="checkbox" name="accessibility" value="${e}" data-testid="search-accessibility-${e}"> ${esc(t(`acc.${e}`))}</label>`).join('')}</fieldset>
      <button type="submit" class="primary" data-testid="search-submit">${esc(t('search'))}</button>
    </form>
    <p class="error" role="alert" id="search-error" data-testid="search-error"></p>
    <div id="results" aria-live="polite"></div>
    <details class="panel" id="find-time" data-testid="find-time" hidden>
      <summary data-testid="find-time-toggle">${esc(t('findTime.heading'))}</summary>
      <form id="find-time-form" class="filters" novalidate>
        <label>${dateLabel('dateFrom')}${dateInput({ name: 'from', value: date, required: true, testid: 'ft-from' })}</label>
        <label>${dateLabel('dateTo')}${dateInput({ name: 'to', value: addDays(date, 4), required: true, testid: 'ft-to' })}</label>
        <label>${esc(t('findTime.duration'))}<select name="duration" data-testid="ft-duration">${Array.from({ length: state.config.rules.maxDurationMinutes / 15 }, (_, i) => (i + 1) * 15).map((d) => `<option value="${d}" ${d === 60 ? 'selected' : ''}>${durationText(d)}</option>`).join('')}</select></label>
        <label>${esc(t('people'))}<input type="number" name="minCapacity" min="1" value="1" data-testid="ft-people"></label>
        <button type="submit" data-testid="ft-submit">${esc(t('findTime.submit'))}</button>
      </form>
      <p class="error" role="alert" id="ft-error" data-testid="ft-error"></p>
      <ul id="ft-results" class="slots" data-testid="ft-results"></ul>
    </details>`;
  const form = $('#search-form');
  form.addEventListener('submit', (e) => { e.preventDefault(); search(); });
  form.start.addEventListener('change', () => {
    if (toMinutes(form.end.value) <= toMinutes(form.start.value)) form.end.value = toTime(Math.min(toMinutes(form.start.value) + 60, toMinutes(DAY_CLOSE)));
  });
  $('#find-time-form').addEventListener('submit', findTime);
  $('#results').addEventListener('click', onResultClick);
  $('#ft-results').addEventListener('click', onResultClick);
  const findTimePanel = $('#find-time');
  search().finally(() => { findTimePanel.hidden = false; });      // below the results: shown once they no longer push it down (VIEW-18)
}

function criteria() {
  const form = $('#search-form');
  const params = new URLSearchParams({ date: readDate(form.date), start: form.start.value, end: form.end.value });
  if (form.buildingId.value) params.set('buildingId', form.buildingId.value);
  if (form.q.value.trim()) params.set('q', form.q.value);
  if (Number(form.minCapacity.value) >= 1) params.set('minCapacity', form.minCapacity.value);
  for (const name of ['equipment', 'accessibility']) {
    const chosen = $$(`[name=${name}]:checked`, form).map((c) => c.value);
    if (chosen.length) params.set(name, chosen.join(','));
  }
  remembered.building = form.buildingId.value || remembered.building;
  remembered.date = params.get('date');
  return params;
}

async function search() {
  showError('#search-error');
  let params;
  try { params = criteria(); } catch (error) { showError('#search-error', error); return; }
  const results = $('#results');
  try {
    const { data } = await api('GET', `/rooms?${params}`);
    const rows = data.rooms.map((room) => `
      <tr data-testid="room-row" data-room-id="${esc(room.id)}">
        <td data-label="${esc(t('room'))}"><strong>${esc(room.name)}</strong><br><span class="muted">${esc(room.buildingName)}, ${esc(t('floor'))} ${room.floor} (${esc(room.floorName)})${room.sizeM2 ? ` · ${room.sizeM2} m²` : ''}</span>${room.notes ? `<br><span class="muted" data-testid="room-notes">${esc(room.notes)}</span>` : ''}${roomDates(room) ? `<br><span class="muted" data-testid="room-dates">${esc(roomDates(room))}</span>` : ''}${room.offLimitsFrom ? `<br><span class="muted" data-testid="room-off">${esc(offLimitsText(room))}</span>` : ''}</td>
        <td data-label="${esc(t('seats'))}">${room.capacity}</td>
        <td data-label="${esc(t('equipment'))}">${esc(room.equipment.map((e) => t(`eq.${e}`)).join(', ') || '–')}
          ${room.accessibility.length ? `<br><span class="muted">${esc(room.accessibility.map((a) => t(`acc.${a}`)).join(', '))}</span>` : ''}</td>
        <td data-label="${esc(t('status'))}"><span class="badge ${room.available ? 'free' : 'busy'}" data-testid="room-status">${esc(room.available ? t('free') : t(`reason.${room.unavailableReason}`))}</span>
          ${room.policies.requiresApproval ? `<br><span class="muted">${esc(t('booking.approvalShort'))}</span>` : ''}</td>
        <td>${room.available && can('write') ? `<button type="button" class="primary" data-book="${esc(room.id)}" data-testid="book-room">${esc(t('book'))}</button>`
          : room.unavailableReason === 'booked' && can('write') ? `<button type="button" data-wait="${esc(room.id)}" data-testid="join-waitlist">${esc(t('waitlist.join'))}</button>` : ''}</td>
      </tr>`).join('');
    const suggestions = (data.suggestions || []).map((s) => `
      <li data-testid="suggestion"><button type="button" class="link" data-book="${esc(s.roomId)}" data-date="${esc(s.date)}" data-start="${esc(s.start)}" data-end="${esc(s.end)}">
        ${esc(s.type === 'other-time' ? t('suggest.otherTime', { room: s.roomName, start: s.start, end: s.end }) : t('suggest.missing', { room: s.roomName, missing: t(`eq.${s.missing}`) }))}</button></li>`).join('');
    results.innerHTML = `${data.similar ? `<p class="muted" data-testid="search-similar">${esc(t('search.similar'))}</p>` : ''}
      <table class="list" data-testid="room-results"><caption class="sr-only">${esc(t('find.caption'))}</caption>
        <thead><tr><th scope="col">${esc(t('room'))}</th><th scope="col">${esc(t('seats'))}</th><th scope="col">${esc(t('equipment'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
        <tbody>${rows || `<tr><td colspan="5" class="muted" data-testid="no-rooms">${esc(t('find.none'))}</td></tr>`}</tbody></table>
      ${suggestions ? `<h3>${esc(t('suggest.heading'))}</h3><ul class="slots" data-testid="suggestions">${suggestions}</ul>` : ''}`;
  } catch (error) { results.innerHTML = ''; showError('#search-error', error); }
}

async function onResultClick(event) {
  const target = event.target.closest('button');
  if (!target) return;
  const form = $('#search-form');
  if (target.dataset.book) {
    openBookingDialog({ roomId: target.dataset.book, date: target.dataset.date || remembered.date, start: target.dataset.start || form.start.value,
      end: target.dataset.end || form.end.value, people: Number(form.minCapacity.value) || 1, onDone: search });
  } else if (target.dataset.wait) {
    const slot = { roomId: target.dataset.wait, date: remembered.date, start: form.start.value, end: form.end.value };
    const join = async (userId) => {
      const { data, status } = await api('POST', '/waitlist', userId === state.user.id ? slot : { ...slot, userId });
      const values = { position: data.position, room: roomById(data.roomId).name, name: data.contactName };
      toast(t(userId !== state.user.id ? 'waitlist.joinedFor' : status === 201 ? 'waitlist.joined' : 'waitlist.already', values));
    };
    const others = state.user.delegators || [];
    if (others.length) {                               // BR-26: an assistant can wait for the people they act for
      openForm({ title: t('waitlist.join'), testid: 'wait-dialog', submitLabel: t('waitlist.join'),
        fields: [{ name: 'userId', label: t('waitlist.for'), type: 'select', value: state.user.id, testid: 'wait-for',
          options: [[state.user.id, `${state.user.displayName} (${t('me')})`], ...others.map((u) => [u.id, u.displayName])] }],
        onSubmit: ({ userId }) => join(userId) });
      return;
    }
    try { await join(state.user.id); } catch (error) { showError('#search-error', error); }
  }
}

async function findTime(event) {
  event.preventDefault();
  const form = event.target;
  showError('#ft-error');
  let from;
  let to;
  try { from = readDate(form.from); to = readDate(form.to); } catch (error) { showError('#ft-error', error); return; }
  const params = new URLSearchParams({ from, to, duration: form.duration.value });
  if (Number(form.minCapacity.value) > 1) params.set('minCapacity', form.minCapacity.value);
  const building = $('#search-form').buildingId.value;
  if (building) params.set('buildingId', building);
  try {
    const { data } = await api('GET', `/find-time?${params}`);
    $('#ft-results').innerHTML = data.slots.map((s) => `<li data-testid="ft-slot"><button type="button" class="link" data-book="${esc(s.roomId)}" data-date="${esc(s.date)}" data-start="${esc(s.start)}" data-end="${esc(s.end)}">
      ${esc(`${formatDay(s.date)} ${s.start}–${s.end} · ${s.roomName}`)}</button></li>`).join('') || `<li class="muted">${esc(t('findTime.none'))}</li>`;
  } catch (error) { showError('#ft-error', error); }
}

// ---------- day view ----------
export function renderSchedule(main, params) {
  const date = params.get('date') || defaultDate();
  const building = params.get('building') || remembered.building;
  main.innerHTML = `
    <h2>${esc(t('schedule.heading'))}</h2>
    <div class="filters">
      <label>${esc(t('building'))}<select id="sched-building" data-testid="schedule-building">${buildingOptions(building)}</select></label>
      <label>${dateLabel('date')}${dateInput({ id: 'sched-date', value: date, required: true, testid: 'schedule-date' })}</label>
      <button type="button" id="sched-prev" data-testid="schedule-prev" aria-label="${esc(t('schedule.prev'))}">←</button>
      <button type="button" id="sched-next" data-testid="schedule-next" aria-label="${esc(t('schedule.next'))}">→</button>
    </div>
    <p class="muted">${esc(t('schedule.hint'))}</p>
    <p class="error" role="alert" id="sched-error" data-testid="schedule-error"></p>
    <div id="schedule" class="schedule" data-testid="schedule"></div>`;
  const go = (d, b) => { location.hash = `#/schedule?building=${encodeURIComponent(b)}&date=${encodeURIComponent(d)}`; };
  $('#sched-building').addEventListener('change', (e) => go(date, e.target.value));
  $('#sched-date').addEventListener('change', (e) => {
    try { go(readDate(e.target), $('#sched-building').value); } catch (error) { showError('#sched-error', error); }
  });
  $('#sched-prev').addEventListener('click', () => go(addDays(date, -1), $('#sched-building').value));
  $('#sched-next').addEventListener('click', () => go(addDays(date, 1), $('#sched-building').value));
  remembered.building = building;
  remembered.date = date;
  loadDay(building, date);
}

async function loadDay(buildingId, date) {
  const container = $('#schedule');
  showError('#sched-error');
  try {
    const { data } = await api('GET', `/buildings/${encodeURIComponent(buildingId)}/schedule?date=${encodeURIComponent(date)}`);   // NFR-04: one request
    const b = buildingById(buildingId);
    const spans = data.rooms.map((r) => r.openingHours).filter(Boolean);
    const open = spans.length ? toMinutes(spans[0].open) : toMinutes(DAY_OPEN);
    const close = spans.length ? toMinutes(spans[0].close) : toMinutes(DAY_CLOSE);
    const span = close - open;
    const pct = (m) => ((m - open) / span) * 100;
    container.style.setProperty('--hour', `${(60 / span) * 100}%`);      // the hour lines follow the opening hours
    let hours = '';
    for (let m = open; m <= close; m += 60) hours += `<span data-style="left:${pct(m)}%">${toTime(m).slice(0, 2)}</span>`;
    const closure = data.rooms[0] && data.rooms[0].closures.find((c) => !c.start);
    renderStyled(container, `<div class="sched-row sched-head"><span>${esc(formatDay(date))} · ${esc(b.timeZone)}</span><div class="hours" aria-hidden="true">${hours}</div></div>` +
      (!spans.length || closure ? `<p class="muted" data-testid="schedule-closed">${esc(closure ? t('schedule.closedFor', { name: closure.name }) : t('schedule.closed'))}</p>` : '') +
      data.rooms.map((day) => `
        <div class="sched-row" data-testid="schedule-row" data-room-id="${esc(day.room.id)}">
          <span>${esc(day.room.name)} <span class="muted">(${day.room.capacity})</span>${day.unavailableReason ? `<br><span class="muted" data-testid="schedule-unavailable">${esc(t(`reason.${day.unavailableReason}`))}</span>` : day.room.offLimitsFrom?.startsWith(date) ? `<br><span class="muted" data-testid="schedule-off">${esc(offLimitsText(day.room))}</span>` : ''}</span>
          <div class="track" role="group" aria-label="${esc(t('schedule.trackLabel', { room: day.room.name }))}">
            ${day.free.map((f) => can('write') ? `<button type="button" class="gap" data-room="${esc(day.room.id)}" data-start="${esc(f.start)}" data-end="${esc(f.end)}"
              data-style="left:${pct(toMinutes(f.start))}%;width:${pct(toMinutes(f.end)) - pct(toMinutes(f.start))}%" data-testid="schedule-free"
              aria-label="${esc(t('schedule.freeLabel', { room: day.room.name, start: f.start, end: f.end }))}"></button>` : '').join('')}
            ${day.bookings.map((bk) => `<div class="block ${esc(bk.status)}" data-testid="schedule-block" data-booking-id="${esc(bk.id)}"
              data-style="left:${pct(toMinutes(bk.start))}%;width:${pct(toMinutes(bk.end)) - pct(toMinutes(bk.start))}%"
              title="${esc(`${bk.start}–${bk.end} ${bk.title || t('private')} (${bk.organizerAlias})${bk.createdBy === bk.organizerId ? '' : `. ${t('booking.bookedBy', { name: bk.createdByName })}`}`)}"><span>${esc(bk.start)} ${esc(bk.title || t('private'))}</span><span data-testid="schedule-organizer">${esc(bk.organizerAlias)}</span>${madeByOther(bk)}</div>`).join('')}
            ${day.maintenance.map((m) => `<div class="block maintenance" data-testid="schedule-maintenance" data-style="left:${pct(toMinutes(m.start))}%;width:${pct(toMinutes(m.end)) - pct(toMinutes(m.start))}%"
              title="${esc(m.reason)}"><span>${esc(t('maintenance'))}</span></div>`).join('')}
          </div>
        </div>`).join(''));
    container.onclick = (event) => {
      const gap = event.target.closest('.gap');
      if (!gap) return;
      // CAL-02: nearest 30-minute slot inside the clicked free gap.
      const rect = gap.getBoundingClientRect();
      const gapStart = toMinutes(gap.dataset.start);
      const gapEnd = toMinutes(gap.dataset.end);
      // event.detail is 0 for a click made with the keyboard; WebKit gives those the middle of the area as clientX (E-18).
      const at = event.detail && rect.width ? gapStart + ((event.clientX - rect.left) / rect.width) * (gapEnd - gapStart) : gapStart;
      let start = Math.max(gapStart, Math.round(at / 30) * 30);
      if (start + 30 > gapEnd) start = Math.max(gapStart, gapEnd - 30);
      openBookingDialog({ roomId: gap.dataset.room, date, start: toTime(start), end: toTime(Math.min(start + 60, gapEnd)), onDone: () => loadDay(buildingId, date) });
    };
  } catch (error) { container.innerHTML = ''; showError('#sched-error', error); }
}

// ---------- week view ----------
export async function renderWeek(main, params) {
  const roomId = params.get('room') || 'R-CEDAR';
  const date = params.get('date') || defaultDate();
  main.innerHTML = `
    <h2>${esc(t('week.heading'))}</h2>
    <div class="filters">
      <label>${esc(t('room'))}<select id="week-room" data-testid="week-room">${state.rooms.map((r) => `<option value="${esc(r.id)}" ${r.id === roomId ? 'selected' : ''}>${esc(`${r.name} · ${buildingById(r.buildingId).name}`)}</option>`).join('')}</select></label>
      <label>${dateLabel('date')}${dateInput({ id: 'week-date', value: date, required: true, testid: 'week-date' })}</label>
    </div>
    <p class="error" role="alert" id="week-error" data-testid="week-error"></p>
    <div id="week" class="week" data-testid="week"></div>`;
  const go = () => {
    let day;
    try { day = readDate($('#week-date')); } catch (error) { showError('#week-error', error); return; }
    location.hash = `#/week?room=${encodeURIComponent($('#week-room').value)}&date=${encodeURIComponent(day)}`;
  };
  $('#week-room').addEventListener('change', go);
  $('#week-date').addEventListener('change', go);
  try {
    const { data } = await api('GET', `/rooms/${encodeURIComponent(roomId)}/week?date=${encodeURIComponent(date)}`);
    $('#week').innerHTML = data.days.map((d) => `
      <section class="day" data-testid="week-day" data-date="${esc(d.date)}">
        <h3>${esc(formatDay(d.date))}</h3>
        ${d.openingHours ? '' : `<p class="muted">${esc(t('schedule.closed'))}</p>`}
        ${d.openingHours && d.unavailableReason ? `<p class="muted" data-testid="week-unavailable">${esc(t(`reason.${d.unavailableReason}`))}</p>` : d.room.offLimitsFrom?.startsWith(d.date) ? `<p class="muted" data-testid="week-off">${esc(offLimitsText(d.room))}</p>` : ''}
        <ul>${d.bookings.map((b) => `<li data-testid="week-booking">${esc(`${b.start}–${b.end}`)} ${esc(b.title || t('private'))} <span class="muted"><span data-testid="week-organizer">${esc(b.organizerAlias)}</span>${b.createdBy === b.organizerId ? '' : ` · ${esc(t('booking.bookedBy', { name: b.createdByName }))}`}</span></li>`).join('')}
            ${d.maintenance.map((m) => `<li class="muted">${esc(`${m.start}–${m.end} ${t('maintenance')}`)}</li>`).join('')}
            ${d.closures.map((c) => `<li class="muted">${esc(c.name)}</li>`).join('')}</ul>
      </section>`).join('');
  } catch (error) { showError('#week-error', error); }
}
