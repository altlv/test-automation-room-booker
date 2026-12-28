// Floor view (VIEW-08): the building's floors stacked in CSS 3D, each room a tile coloured free or busy for a time
// slot. No library and no canvas: tiles are real buttons with full labels, so keyboard, screen readers and tests use
// them like any other control. "Flat view" (and prefers-reduced-motion) removes the 3D transform and animation.
import { $, dateInput, dateLabel, readDate, api, esc, nextWorkday, renderStyled, showError, state, t, timeOptions, weekday } from './core.js';
import { openBookingDialog } from './booking-dialog.js';

const FLAT_KEY = 'floors.flat';

export function renderFloors(main, params) {
  const today = state.config.today;
  const building = params.get('buildingId') || state.buildings[0].id;
  const date = params.get('date') || nextWorkday(today, [0, 6].includes(weekday(today)) ? 1 : 0);
  const start = params.get('start') || '09:00';
  const end = params.get('end') || '10:00';
  const flat = localStorage.getItem(FLAT_KEY) === '1';
  main.innerHTML = `
    <h2>${esc(t('floors.heading'))}</h2>
    <form id="floors-form" class="filters" data-testid="floors-form" novalidate>
      <label>${esc(t('building'))}<select name="buildingId" data-testid="floors-building">
        ${state.buildings.map((b) => `<option value="${esc(b.id)}" ${b.id === building ? 'selected' : ''}>${esc(b.name)}</option>`).join('')}</select></label>
      <label>${dateLabel('date')}${dateInput({ name: 'date', value: date, min: today, required: true, testid: 'floors-date' })}</label>
      <label>${esc(t('from'))}<select name="start" data-testid="floors-start">${timeOptions().slice(0, -1).map((v) => `<option ${v === start ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label>${esc(t('to'))}<select name="end" data-testid="floors-end">${timeOptions().slice(1).map((v) => `<option ${v === end ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <button type="submit" class="primary" data-testid="floors-submit">${esc(t('search'))}</button>
      <label class="check"><input type="checkbox" name="flat" ${flat ? 'checked' : ''} data-testid="floors-flat"> ${esc(t('floors.flat'))}</label>
    </form>
    <p class="error" role="alert" id="floors-error" data-testid="floors-error"></p>
    <p class="legend muted"><span class="swatch free"></span> ${esc(t('free'))} <span class="swatch busy"></span> ${esc(t('floors.busy'))}
      <span class="swatch closed"></span> ${esc(t('floors.unavailable'))}</p>
    <div class="floors-scene ${flat ? 'flat' : ''}" id="floors-scene" data-testid="floors-scene" aria-live="polite"></div>`;
  const form = $('#floors-form');
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    let day;
    try { day = readDate(form.date); } catch (error) { showError('#floors-error', error); return; }
    const q = new URLSearchParams({ buildingId: form.buildingId.value, date: day, start: form.start.value, end: form.end.value });
    location.hash = `#/floors?${q}`;
  });
  form.flat.addEventListener('change', () => {
    localStorage.setItem(FLAT_KEY, form.flat.checked ? '1' : '0');
    $('#floors-scene').classList.toggle('flat', form.flat.checked);
  });
  const load = () => draw(building, date, start, end);
  $('#floors-scene').addEventListener('click', (event) => {
    const tile = event.target.closest('[data-room-id]');
    if (!tile || tile.getAttribute('aria-disabled') === 'true') return;
    openBookingDialog({ roomId: tile.dataset.roomId, date, start, end, people: 1, onDone: load });
  });
  load();
}

async function draw(buildingId, date, start, end) {
  showError('#floors-error');
  const scene = $('#floors-scene');
  try {
    const { data } = await api('GET', `/rooms?${new URLSearchParams({ buildingId, date, start, end })}`);
    const floors = [...new Set(data.rooms.map((r) => r.floor))].sort((a, b) => a - b);
    // Top floor first in the DOM (reading order); the 3D transform lifts each floor by its level.
    scene.style.setProperty('--floors', String(floors.length));
    const stack = `<div class="floors-stack">${floors.slice().reverse().map((floor) => {
      const rooms = data.rooms.filter((r) => r.floor === floor).sort((a, b) => a.name.localeCompare(b.name));
      const heading = `${t('floors.floor', { n: floor })} · ${rooms[0].floorName}`;
      return `<section class="floor" data-style="--level:${floors.indexOf(floor)}" aria-label="${esc(heading)}" data-testid="floor" data-floor="${floor}">
        <h3 class="floor-label">${esc(heading)}</h3>
        <div class="floor-plate">${rooms.map((r) => {
          const status = r.available ? 'free' : r.unavailableReason === 'booked' ? 'busy' : 'closed';
          const statusText = r.available ? t('free') : t(`reason.${r.unavailableReason}`);
          // The label starts with the visible text ("Ember 20"), so voice control users can say what they see
          // (WCAG 2.5.3 Label in Name).
          const label = t('floors.room', { name: r.name, seats: r.capacity, status: statusText });
          return `<button type="button" class="room-tile ${status}" data-style="--seats:${r.capacity}" data-room-id="${esc(r.id)}" data-status="${status}"
            data-testid="floor-room" aria-label="${esc(label)}" title="${esc(label)}" ${r.available ? '' : 'aria-disabled="true"'}>
            <span class="room-name">${esc(r.name)}</span> <span class="room-seats">${r.capacity}</span></button>`;
        }).join('')}</div></section>`;
    }).join('')}</div>`;
    renderStyled(scene, stack);   // every API value above went through esc() or is a number
  } catch (error) { scene.innerHTML = ''; showError('#floors-error', error); }
}
