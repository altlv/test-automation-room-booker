// App shell: session, navigation by role, hash routing, clock and unread count.
import { $, api, applyConfig, can, closeDialog, esc, formatStamp, loadLanguage, state, t, toast } from './core.js';
import { renderFind, renderSchedule, renderWeek } from './views-rooms.js';
import { renderAllBookings, renderApprovals, renderBookings, renderNotifications, renderWaitlist } from './views-bookings.js';
import { adminSections, renderAdmin } from './views-admin.js';
import { renderAudit, renderReports, renderSettings, renderSignIn, renderWorkshops } from './views-other.js';
import { renderFloors } from './views-floors.js';
import { renderHelp, renderSupportInbox } from './views-support.js';
import { registerTools, unregisterTools } from './webmcp.js';

const ROUTES = {
  find: { render: renderFind, label: 'nav.find' },
  schedule: { render: renderSchedule, label: 'nav.schedule' },
  week: { render: renderWeek, label: 'nav.week' },
  floors: { render: renderFloors, label: 'nav.floors' },
  bookings: { render: renderBookings, label: 'nav.bookings' },
  waitlist: { render: renderWaitlist, label: 'nav.waitlist', open: () => can('write') },
  all: { render: renderAllBookings, label: 'nav.all', open: () => can('read') },
  approvals: { render: renderApprovals, label: 'nav.approvals', open: () => can('approvals') || state.user.role === 'auditor' },
  admin: { render: renderAdmin, label: 'nav.admin', open: () => adminSections().length > 0 },
  reports: { render: renderReports, label: 'nav.reports', open: () => can('reports') },
  audit: { render: renderAudit, label: 'nav.audit', open: () => can('audit') },
  support: { render: renderSupportInbox, label: 'nav.support', open: () => can('support') },
  workshops: { render: renderWorkshops, label: 'nav.workshops' },
  help: { render: renderHelp, label: 'nav.help' },
  settings: { render: renderSettings, label: 'nav.settings' },
  notifications: { render: renderNotifications, label: 'nav.notifications', hidden: true },
};

const GROUPS = [
  ['menu.book', ['find', 'schedule', 'week', 'floors', 'bookings', 'waitlist', 'workshops']],
  ['menu.manage', ['all', 'approvals', 'admin', 'reports', 'audit', 'support']],
  ['menu.you', ['help', 'settings']],
];

const allowed = (route) => !route.open || route.open();       // VIEW-01: by role and by permission (AUTH-08)

function parseHash() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  return { name: path || 'find', params: new URLSearchParams(query) };
}

function renderNav(current) {
  // VIEW-17: grouped by purpose; beside the page on a wide screen, above it on a narrow one (styles.css).
  $('#nav').innerHTML = GROUPS.map(([title, names]) => {
    const links = names.filter((name) => allowed(ROUTES[name]))
      .map((name) => `<a href="#/${name}" data-testid="nav-${name}" ${name === current ? 'aria-current="page"' : ''}>${esc(t(ROUTES[name].label))}</a>`).join('');
    return links && `<div class="nav-group" role="group" aria-label="${esc(t(title))}" data-testid="${title.replace('.', '-')}"><p class="nav-title" aria-hidden="true">${esc(t(title))}</p>${links}</div>`;
  }).join('');
}

async function route() {
  const main = $('#main');
  if (!state.user) { renderSignIn(main, signedIn); return; }
  let { name, params } = parseHash();
  if (!ROUTES[name] || !allowed(ROUTES[name])) name = 'find';
  renderNav(name);
  document.title = `${t(ROUTES[name].label)} · ${t('appName')}`;
  try { await ROUTES[name].render(main, params); } catch (error) { main.insertAdjacentHTML('afterbegin', `<p class="error" role="alert">${esc(error.message)}</p>`); }
}

async function loadReference() {
  const [{ data: config }, { data: rooms }, { data: directory }] = await Promise.all([api('GET', '/config'), api('GET', '/rooms'), api('GET', '/users/directory')]);
  applyConfig(config);
  state.rooms = rooms.rooms;
  state.directory = directory.users;
}

async function signedIn(user) {
  state.user = user;
  await loadReference();
  $('#session').hidden = false;
  $('#nav').hidden = false;
  $('#who').textContent = `${user.displayName} · ${t(`role.${user.role}`)}`;
  showClock();
  pollUnread();
  registerTools();
  if (!location.hash || location.hash === '#/') location.hash = '#/find';
  else route();
}

function showClock() {
  const c = state.config;
  $('#clock').textContent = `${t('clock.label')} ${formatStamp(c.now)}${c.clockFrozen ? ` (${t('clock.frozen')})` : ''}`;
}

let unreadTimer;
async function pollUnread() {
  clearTimeout(unreadTimer);
  if (!state.user) return;
  try {
    const { data } = await api('GET', '/me/notifications?unread=true&limit=1');
    showUnread(data.unread);
  } catch { /* signed out or offline: try later */ }
  unreadTimer = setTimeout(pollUnread, 30000);
}

function showUnread(count) {
  const el = $('#unread');
  el.textContent = count ? String(count) : '';
  el.setAttribute('aria-label', t('notifications.unread', { n: count }));
}

document.addEventListener('unread', (event) => showUnread(event.detail));
document.addEventListener('signed-out', () => {
  if (!state.user) return;
  state.user = null;
  state.csrf = null;
  state.access = null;
  unregisterTools();
  // VIEW-11: nothing of the previous user stays in the page: dialogs and their drafts, lists, the directory.
  const dialog = $('#dialog');
  if (dialog.open) dialog.close();
  dialog.innerHTML = '';
  Object.assign(state, { config: null, rooms: [], buildings: [], directory: [] });
  $('#main').innerHTML = '';
  $('#who').textContent = '';
  $('#session').hidden = true;
  $('#nav').hidden = true;
  $('#nav').innerHTML = '';
  route();
});

// AUTH-10: somebody changed what this person may do while the page is open. The menu follows at once. A page they may no
// longer see is left; one whose buttons depend on it is drawn again, but never under an open dialog.
const BY_RIGHTS = ['admin', 'all', 'approvals', 'audit', 'bookings', 'reports', 'support', 'waitlist', 'find', 'schedule'];
function whenDialogClosed(work) {
  const dialog = $('#dialog');
  if (!dialog.open) { work(); return; }
  // One dialog can replace another (a question after a form), so look again a moment after each closes.
  dialog.addEventListener('close', () => setTimeout(() => whenDialogClosed(work)), { once: true });
}
const rights = (user) => JSON.stringify([user.role, user.permissions, user.delegators]);
document.addEventListener('access-changed', async () => {
  if (!state.user) return;
  const before = rights(state.user);
  let user;
  try { ({ data: { user } } = await api('GET', '/auth/me')); } catch { return; }      // signed out or offline: nothing to update
  if (!state.user || state.user.id !== user.id || rights(user) === before) return;
  state.user = user;
  $('#who').textContent = `${user.displayName} · ${t(`role.${user.role}`)}`;
  registerTools();
  const { name, params } = parseHash();
  const open = ROUTES[name] ?? ROUTES.find;
  const lostSection = name === 'admin' && params.get('section') && !adminSections().includes(params.get('section'));
  toast(t(allowed(open) && !lostSection ? 'access.changed' : 'access.pageGone'));
  if (!allowed(open)) { closeDialog(); location.hash = '#/find'; return; }
  renderNav(name);
  if (lostSection) closeDialog();
  if (lostSection || BY_RIGHTS.includes(name)) whenDialogClosed(route);
});

window.addEventListener('hashchange', route);

$('#sign-out').addEventListener('click', async () => {
  try { await api('POST', '/auth/logout'); } finally {
    document.dispatchEvent(new CustomEvent('signed-out'));
  }
});

$('#lang').addEventListener('change', async (event) => {
  await loadLanguage(event.target.value);
  if (state.user) { $('#who').textContent = `${state.user.displayName} · ${t(`role.${state.user.role}`)}`; showClock(); registerTools(); }
  route();
});

(async function start() {
  const lang = localStorage.getItem('lang') || (navigator.language || 'en').slice(0, 2);
  await loadLanguage(['en', 'de'].includes(lang) ? lang : 'en');
  $('#lang').value = state.lang;
  try {
    const { data } = await api('GET', '/auth/me');
    state.csrf = data.csrfToken;
    await signedIn(data.user);
  } catch {
    route();
  }
})();
