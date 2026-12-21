// Negative controls: plant one defect at a time in the app, run the whole e2e suite, and record which tests fail.
// A defect that no test catches is a gap. Every file is restored afterwards, also when the run is interrupted.
// Usage: node scripts/negative-controls.mjs [--shard=i/n] [defect-id ...]
// Runs the Chromium browser tests and BDD scenarios (projects e2e and bdd); --shard splits the defects over parallel
// CI jobs. First it runs the suite on the unchanged code (skip with --no-baseline) and stops with exit 2 if anything
// fails there. Exits 1 when any defect is not caught.
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';

const APP = path.resolve(import.meta.dirname, '..', '..');
const E2E = path.resolve(import.meta.dirname, '..');
const DEFECTS = [
  { id: 'cancel-without-asking', file: 'static/js/webmcp.js', what: 'cancel_booking skips the person\'s confirmation',
    from: "const confirmed = client?.requestUserInteraction ? await client.requestUserInteraction(ask) : await ask();", to: 'const confirmed = true;' },
  { id: 'cancel-without-if-match', file: 'static/js/webmcp.js', what: 'cancel_booking sends no If-Match version',
    from: ", { 'If-Match': `\"${booking.version}\"` });", to: ');' },
  { id: 'write-tools-for-everyone', file: 'static/js/webmcp.js', what: 'book/cancel tools registered for auditors too',
    from: "  if (can('write')) {\n    tools.push(tool({\n      name: 'book_room',", to: "  if (true) {\n    tools.push(tool({\n      name: 'book_room'," },
  { id: 'no-unregister-on-sign-out', file: 'static/js/webmcp.js', what: 'sign-out does not abort the tools\' signal',
    from: '  if (controller) controller.abort();', to: '' },
  { id: 'no-argument-validation', file: 'static/js/webmcp.js', what: 'execute() skips the schema check',
    from: '      const problems = validate(definition.inputSchema, input);', to: '      const problems = [];' },
  { id: 'list-ignores-include-removed', file: 'static/js/webmcp.js', what: 'list_my_bookings always hides removed bookings',
    from: "    if (!includeRemoved) params.set('status', 'pending,active,checked_in');", to: "    params.set('status', 'pending,active,checked_in');" },
  { id: 'booked-shown-as-closed', file: 'static/js/views-floors.js', what: 'floor view colours booked rooms as unavailable',
    from: "r.unavailableReason === 'booked' ? 'busy' : 'closed'", to: "'closed'" },
  { id: 'busy-tile-opens-dialog', file: 'static/js/views-floors.js', what: 'clicking a disabled tile still opens the booking dialog',
    from: "if (!tile || tile.getAttribute('aria-disabled') === 'true') return;", to: 'if (!tile) return;' },
  { id: 'reduced-motion-keeps-3d', file: 'static/styles.css', what: 'reduced motion keeps the 3D transform (the defect found on 2026-12-20)',
    from: '  .floors-stack, .floor, .room-tile { transform:none !important; transition:none; }\n  .floors-stack { display:flex; flex-direction:column; gap:28px; }\n  .floor-label { position:static; margin-bottom:4px; }\n}',
    to: '  .floors-stack, .room-tile { transition:none; }\n}' },
  { id: 'removed-shown-by-default', file: 'static/js/views-bookings.js', what: 'All bookings shows removed bookings by default',
    from: "const hiding = !f('status') && !showRemoved;", to: 'const hiding = false;' },
  { id: 'released-not-removed', file: 'static/js/views-bookings.js', what: 'released bookings are not treated as removed',
    from: "const REMOVED = 'cancelled,released,rejected';\n", to: "const REMOVED = 'cancelled,rejected';\n" },
  { id: 'csp-allows-inline-script', file: 'booking/api.py', what: "the page CSP allows inline script ('unsafe-inline')",
    from: "CSP = (\"default-src 'self'; script-src 'self'; ", to: "CSP = (\"default-src 'self'; script-src 'self' 'unsafe-inline'; " },
  { id: 'framing-allowed', file: 'booking/api.py', what: 'X-Frame-Options and frame-ancestors removed',
    from: "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\")", to: "connect-src 'self'; base-uri 'none'; form-action 'self'\")",
    also: { from: "response.headers['X-Frame-Options'] = 'DENY'", to: 'pass  # X-Frame-Options removed by the planted defect' } },
  { id: 'cookie-readable-by-script', file: 'booking/api.py', what: 'the session cookie is not HttpOnly',
    from: 'response.set_cookie(COOKIE, value, httponly=True,', to: 'response.set_cookie(COOKIE, value, httponly=False,' },
  { id: 'tile-label-not-visible-text', file: 'static/i18n/en.json', what: 'the floor tile label no longer starts with its visible text (WCAG 2.5.3)',
    from: '"floors.room": "{name} {seats} seats, {status}"', to: '"floors.room": "{name}, {seats} seats, {status}"' },
  { id: 'small-checkboxes', file: 'static/styles.css', what: 'checkboxes back below the 24 px target size (WCAG 2.5.8)',
    from: 'label.check input[type="checkbox"] { width:24px; height:24px; margin:0; flex:none; }', to: '' },
  { id: 'overlap-not-checked', file: 'booking/bookings.py', what: 'the server stops checking for overlapping bookings (BR-10)',
    from: 'found = clash(connection, room, day.isoformat(), start, end, ignore_id)', to: 'found = None' },
  { id: 'no-show-never-released', file: 'booking/bookings.py', what: 'the no-show job never releases anything (CHK-02)',
    from: "if local_dt(row['date'], row['start_min']) + timedelta(minutes=15) > settings.clock.local(row['time_zone']):", to: 'if True:' },
  { id: 'approval-skipped', file: 'booking/bookings.py', what: 'bookings that need approval become active at once (BR-18)',
    from: "status = 'pending' if needs_approval else 'active'", to: "status = 'active'" },
  // ---------- help and support (SUP), added 2026-12-20 ----------
  { id: 'support-others-can-read', file: 'booking/support.py', what: 'anyone signed in can open any support request (SUP-02)',
    from: "if row is None or not (actor.is_admin or row['requester_id'] == actor.id):", to: 'if row is None:' },
  { id: 'support-closed-accepts-messages', file: 'booking/support.py', what: 'a closed request still takes messages (SUP-03)',
    from: "if row['status'] == 'closed':                                                         # SUP-03", to: 'if False:' },
  { id: 'support-closed-shown-by-default', file: 'booking/support.py', what: 'the inbox lists closed requests by default (SUP-05)',
    from: '        elif not include_closed:', to: '        elif False:' },
  { id: 'support-reply-not-notified', file: 'booking/support.py', what: 'the requester is not told about a reply (SUP-06)',
    from: "notify(connection, self.settings, [row['requester_id']], 'SUPPORT_REPLY', None, f\"Reply: {row['subject']}\",",
    to: "(lambda *a, **k: None)(connection, self.settings, [row['requester_id']], 'SUPPORT_REPLY', None, f\"Reply: {row['subject']}\"," },
  { id: 'support-message-as-html', file: 'static/js/views-support.js', what: 'message text is rendered as HTML (SUP-09)',
    from: '<p class="message-body">${esc(m.body)}</p>', to: '<p class="message-body">${m.body}</p>' },
  { id: 'support-new-key-per-submit', file: 'static/js/views-support.js', what: 'each submit gets a new requestKey, so a double submit makes two requests',
    from: 'requestKey: key };', to: 'requestKey: newKey() };' },
  // ---------- fixes from the 2026-12-20 exploratory sessions (EXPLORATORY.md) ----------
  { id: 'find-default-in-the-past', file: 'static/js/views-rooms.js', what: 'Find a room always opens at 09:00, in the past after 09:00 (E-01)',
    from: "  if (date !== state.config.today) return ['09:00', '10:00'];", to: "  return ['09:00', '10:00'];" },
  { id: 'pending-never-counted', file: 'static/js/core.js', what: 'data-pending-requests never rises while a request is in flight (TEST-10)',
    from: 'async function tracked(work) {\n  setPending(1);\n  try { return await work(); } finally { setPending(-1); }',
    to: 'async function tracked(work) {\n  return work();' },
  { id: 'pending-stuck-after-error', file: 'static/js/core.js', what: 'a failed request never counts down (TEST-10)',
    from: '  try { return await work(); } finally { setPending(-1); }', to: '  const result = await work(); setPending(-1); return result;' },
  { id: 'invites-ignore-ticks', file: 'static/js/core.js', what: 'the invite checklist sends every name, ticked or not (E-11)',
    from: '.filter((box) => box.name === f.name && box.checked)', to: '.filter((box) => box.name === f.name)' },
  { id: 'booked-message-shows-id', file: 'static/i18n/en.json', what: 'the Booked message shows the internal booking ID again (E-12)',
    from: '"booking.created": "Booked {room} {start}–{end}"', to: '"booking.created": "Booked {room} {start}–{end} ({id})"' },
  { id: 'support-reply-without-version', file: 'static/js/views-support.js', what: 'the page sends replies without If-Match (SUP-10)',
    from: "{ message: text }, ifMatch(r));", to: '{ message: text });' },
  { id: 'support-ignores-version', file: 'booking/support.py', what: 'the server ignores a stale If-Match on support replies (SUP-10)',
    from: "        if expected is not None and expected != row['version']:\n            raise AppError(412, 'PRECONDITION_FAILED', 'The request was changed",
    to: "        if False:\n            raise AppError(412, 'PRECONDITION_FAILED', 'The request was changed" },
  { id: 'stamps-in-browser-time', file: 'static/js/core.js', what: 'date-times use the browser time zone (E-02)',
    from: "timeStyle: 'short', timeZone: OFFICE_TZ }", to: "timeStyle: 'short' }" },
  { id: 'reminder-raw-path', file: 'booking/bookings.py', what: 'the reminder carries a raw path instead of a link (E-03)',
    from: 'in My bookings." if row', to: "in My bookings: /#bookings?checkIn={row['id']}\" if row" },
  { id: 'check-in-always-offered', file: 'static/js/views-bookings.js', what: 'Check in is offered outside the window (E-04)',
    from: 'actions.push(b.checkInOpen ?', to: 'actions.push(true ?' },
  { id: 'sign-out-keeps-drafts', file: 'static/js/app.js', what: 'sign-out leaves the dialog and its draft in the page (E-05)',
    from: "  dialog.innerHTML = '';\n", to: '' },
  { id: 'admin-menu-overflows', file: 'static/styles.css', what: 'the menu scrolls sideways at 1024 px again (E-06)',
    from: '@media (min-width: 641px) { .nav { flex-wrap:wrap; overflow-x:visible; } }', to: '' },
  { id: 'audit-shows-ids', file: 'static/js/views-other.js', what: 'the audit log shows user IDs instead of names (E-07)',
    from: '${esc(personName(e.actor))}', to: '${esc(e.actor)}' },
  { id: 'date-shown-month-first', file: 'static/js/core.js', what: 'date fields show MM/DD/YYYY again (VIEW-15)',
    from: 'return m ? `${m[3]}/${m[2]}/${m[1]}` : \'\';', to: 'return m ? `${m[2]}/${m[3]}/${m[1]}` : \'\';' },
  { id: 'date-read-month-first', file: 'static/js/core.js', what: 'typed dates are read as month first (VIEW-15)',
    from: 'const iso = `${m[3]}-${m[2]}-${m[1]}`;', to: 'const iso = `${m[3]}-${m[1]}-${m[2]}`;' },
  { id: 'date-accepts-impossible-day', file: 'static/js/core.js', what: '31/02/2027 is accepted and rolls over (VIEW-15)',
    from: "&& d.toISOString().slice(0, 10) === iso ? iso : null;", to: "? d.toISOString().slice(0, 10) : null;" },
  { id: 'date-ignores-min', file: 'static/js/core.js', what: 'a day before the first allowed one is not refused (VIEW-15)',
    from: "else if (el.dataset.min && iso < el.dataset.min)", to: "else if (false)" },
  { id: 'date-sent-as-typed', file: 'static/js/core.js', what: 'the typed DD/MM/YYYY text is sent to the API unconverted (VIEW-15)',
    from: "  return iso;\n}", to: "  return text;\n}" },
  { id: 'date-field-keeps-anything', file: 'static/js/core.js', what: 'date fields keep letters and symbols as typed (VIEW-15)',
    from: 'if (cleaned !== el.value) {', to: 'if (false) {' },
];
const args = process.argv.slice(2);
const shardArg = args.find((a) => a.startsWith('--shard='));
const [shard, shards] = shardArg ? shardArg.slice(8).split('/').map(Number) : [1, 1];
if (!(shard >= 1 && shard <= shards)) throw new Error(`--shard must be i/n with 1 <= i <= n, got ${shardArg}`);
const wanted = args.filter((a) => !a.startsWith('--'));
const unknown = wanted.filter((id) => !DEFECTS.some((d) => d.id === id));
if (unknown.length) throw new Error(`Unknown defect id(s): ${unknown.join(', ')}`);
const chosen = DEFECTS.filter((d) => !wanted.length || wanted.includes(d.id)).filter((_, i) => i % shards === shard - 1);
console.log(`Shard ${shard}/${shards}: ${chosen.length} defect(s)`);

/** Runs the Chromium browser tests and BDD scenarios; returns the titles of the tests that did not pass. */
function runSuite() {
  spawnSync('npx', ['bddgen'], { cwd: E2E, shell: true });
  const run = spawnSync('npx', ['playwright', 'test', '--project', 'e2e', '--project', 'bdd', '--reporter=json'], { cwd: E2E, encoding: 'utf-8', shell: true, maxBuffer: 64 * 1024 * 1024,
    env: { ...process.env, PLAYWRIGHT_JSON_OUTPUT_NAME: '' } });
  const start = run.stdout.indexOf('{');
  if (start < 0) throw new Error(`Playwright produced no JSON report:\n${run.stdout}\n${run.stderr}`);
  const report = JSON.parse(run.stdout.slice(start));
  const failed = [];
  const walk = (suite, trail) => {
    for (const spec of suite.specs ?? []) for (const t of spec.tests) if (t.results.some((r) => r.status !== 'passed' && r.status !== 'skipped'))
      failed.push(`${spec.file} › ${[...trail, spec.title].join(' › ')}`);
    for (const child of suite.suites ?? []) walk(child, suite.title && !suite.title.endsWith('.ts') ? [...trail, suite.title] : trail);
  };
  for (const suite of report.suites) walk(suite, []);
  return failed;
}

// The control for the controls: on the unchanged code every test must pass, or a "caught" below could be a flake.
if (!args.includes('--no-baseline')) {
  const failing = runSuite();
  if (failing.length) {
    console.log(`BASELINE FAILED: ${failing.length} test(s) fail on the unchanged code, so no defect result would mean anything:\n${failing.join('\n')}`);
    process.exit(2);
  }
  console.log('Baseline: every test passes on the unchanged code.');
}
const results = [];
for (const defect of chosen) {
  const file = path.join(APP, defect.file);
  const original = readFileSync(file, 'utf-8');
  // A Windows checkout may have CRLF line endings: match the defect's text to the file's.
  if (original.includes('\r\n')) {
    const crlf = (t) => t.replace(/\r?\n/g, '\r\n');
    defect.from = crlf(defect.from); defect.to = crlf(defect.to);
    if (defect.also) { defect.also.from = crlf(defect.also.from); defect.also.to = crlf(defect.also.to); }
  }
  if (original.split(defect.from).length !== 2) throw new Error(`${defect.id}: the text to replace must occur exactly once in ${defect.file}`);
  const restore = () => writeFileSync(file, original);
  process.once('SIGINT', () => { restore(); process.exit(130); });
  let planted = original.replace(defect.from, defect.to);
  if (defect.also) {
    if (planted.split(defect.also.from).length !== 2) throw new Error(`${defect.id}: the second replacement must occur exactly once`);
    planted = planted.replace(defect.also.from, defect.also.to);
  }
  writeFileSync(file, planted);
  const started = Date.now();
  let failed;
  try { failed = runSuite(); } finally { restore(); }
  results.push({ id: defect.id, file: defect.file, what: defect.what, caughtBy: failed.length, failedTests: failed, seconds: Math.round((Date.now() - started) / 1000) });
  console.log(`${failed.length ? 'CAUGHT' : 'GAP   '} ${defect.id}: ${failed.length} failing test(s)`);
}
mkdirSync(path.join(E2E, 'reports'), { recursive: true });
writeFileSync(path.join(E2E, 'reports', shards > 1 ? `negative-controls-${shard}-of-${shards}.json` : 'negative-controls.json'), JSON.stringify({ ranAt: new Date().toISOString(), platform: process.platform, node: process.version, results }, null, 2));
const gaps = results.filter((r) => r.caughtBy === 0);
console.log(gaps.length ? `GAPS: ${gaps.map((g) => g.id).join(', ')}` : `All ${results.length} defects were caught.`);
process.exit(gaps.length ? 1 : 0);
