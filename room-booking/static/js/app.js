// App shell: session, navigation by role, hash routing, clock and unread count.
import { $, api, esc, formatStamp, loadLanguage, state, t } from './core.js';
import { renderFind, renderSchedule, renderWeek } from './views-rooms.js';
import { renderAllBookings, renderApprovals, renderBookings, renderNotifications, renderWaitlist } from './views-bookings.js';
import { renderAdmin } from './views-admin.js';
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
  waitlist: { render: renderWaitlist, label: 'nav.waitlist', roles: ['employee', 'assistant', 'admin'] },
  all: { render: renderAllBookings, label: 'nav.all', roles: ['admin', 'auditor'] },
  approvals: { render: renderApprovals, label: 'nav.approvals', roles: ['admin', 'auditor'] },
  admin: { render: renderAdmin, label: 'nav.admin', roles: ['admin'] },
  reports: { render: renderReports, label: 'nav.reports', roles: ['admin', 'auditor'] },
  audit: { render: renderAudit, label: 'nav.audit', roles: ['admin', 'auditor'] },
  support: { render: renderSupportInbox, label: 'nav.support', roles: ['admin'] },
  workshops: { render: renderWorkshops, label: 'nav.workshops' },
  help: { render: renderHelp, label: 'nav.help' },
  settings: { render: renderSettings, label: 'nav.settings' },
  notifications: { render: renderNotifications, label: 'nav.notifications', hidden: true },
};

const allowed = (route) => !route.roles || route.roles.includes(state.user.role);

function parseHash() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  return { name: path || 'find', params: new URLSearchParams(query) };
}

function renderNav(current) {
  $('#nav').innerHTML = Object.entries(ROUTES).filter(([, r]) => !r.hidden && allowed(r))
    .map(([name, r]) => `<a href="#/${name}" data-testid="nav-${name}" ${name === current ? 'aria-current="page"' : ''}>${esc(t(r.label))}</a>`).join('');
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
  state.config = config;
  state.buildings = config.buildings;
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
