# Room Booking demo app

A meeting-room booking product for a fictional three-building office, built to be a **realistic system under test**
for test automation: UI tests, API tests, contract tests, time-dependent tests and exploratory testing.
It grew out of the ATD 2026 Completion Theater Hackathon starter and still implements that hackathon's
**Session Seat Desk** API (rules version 1.1), so `tools/verify.py` passes against it.

Fictional fixture data only. Nothing is ever sent outside the app: notifications go to an internal outbox.

**Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md) has UML diagrams of the system: context, deployment, server and
page components, the data model, request and booking sequences, state machines and the test harness (SVG copies in
[docs/architecture/](docs/architecture/)).

**Requirements:** [REQUIREMENTS.md](REQUIREMENTS.md) is the product spec: pages by audience (attendees vs facilitators),
roles and permissions, every rule with acceptance criteria, OWASP API Top 10 and Top 10 mapped to controls and tests,
non-functional and testability requirements, and the status of each (✅ done, 🟡 partly).

## Run it

Python 3.11+ (CI: 3.11 on Windows and Ubuntu; developed on Windows with 3.14). From the repository root:

```sh
python -m venv .venv                      # keep the venv OUTSIDE room-booking/ (the kit verifier refuses interpreters inside the app folder)
.venv/bin/pip install -r room-booking/requirements-dev.txt        # Windows: .venv\Scripts\pip ...
cd room-booking
../.venv/bin/python run.py --reset --profile demo                  # fresh fixture + sample bookings on the next weekday
../.venv/bin/python run.py                                          # http://127.0.0.1:8765  (Ctrl+C to stop)
```

Sign in at http://127.0.0.1:8765 with a seeded account. Passwords are `<username>-demo-pass` (fixture data, never real):

| User | Role | Notes |
| --- | --- | --- |
| `ada` | employee | |
| `bo` | employee | |
| `cy` | assistant | may book for `ada` |
| `fran` | facility admin | approvals, rooms, closures, users, reports, audit |
| `aud` | auditor | read-only: everything, changes nothing |

API docs: http://127.0.0.1:8765/docs (OpenAPI at `/openapi.json`). The API lives under `/api/v1/`; the old unversioned
paths still work as aliases. Sign in with `POST /api/v1/auth/login` (cookie plus `X-CSRF-Token` header on writes) or
create a token under *Settings → API tokens* and send `Authorization: Bearer <token>`.

### Seed profiles

`run.py --reset [--profile NAME]` (or `POST /api/v1/test/reset?profile=NAME` with the test API on):

| Profile | Content |
| --- | --- |
| `empty` (default) | 3 buildings, 9 rooms, 5 users, holidays, 2 workshop sessions; no bookings |
| `demo` | plus 9 bookings on the next weekday, including a private one and one waiting for approval |
| `busy-week` | plus about 80 % of HQ hourly slots booked Monday to Friday next week |
| `edge-cases` | plus bookings on every boundary: first and last slot, the whole day, back-to-back, full capacity, buffer, horizon day |

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOST` / `PORT` | `127.0.0.1` / `8765` | Listener. `PORT=0` takes any free port; the address printed at start says which |
| `DATA_DIR` | `room-booking/.state` | Fixture directory; database `DATA_DIR/booking.db` (SQLite). Reset refuses a database it did not create; start refuses an older schema |
| `APP_NOW` | real clock | Freeze the clock, e.g. `2027-01-04T08:00` (read as Europe/Berlin) or with an offset |
| `ENABLE_TEST_API` | off | `1` adds `/api/v1/test/*`, disables rate limiting; refused unless `HOST` is loopback |
| `WORKSHOP_OPEN_API` | `1` | `0` puts the workshop endpoints behind sign-in |
| `DETERMINISTIC_IDS` | off | `1` gives `BK-000001`, `BK-000002`, ... for snapshot tests |
| `RUN_SCHEDULER` | `1` | Background jobs every 30 s (no-show release, reminders, approval timeout, waitlist expiry, anonymizing) |
| `LOG_REQUESTS` | `1` | One JSON log line per request on stdout |
| `ALLOWED_HOSTS` | `127.0.0.1,localhost,[::1]` | Host names the server answers (DNS-rebinding guard); add yours behind a proxy |

## The product in one screen

- **Buildings** with their own time zone and opening hours: Harbour HQ (Berlin), North Office (Helsinki), West Lab (London); all open 07:00–21:30, Monday to Friday, until an admin changes it.
- **Search** by building, floor, seats, equipment and accessibility; best fit first; suggestions when nothing is free; "find a time" across days.
- **Booking rules** BR-01…BR-26: 15-minute slots, opening hours, weekdays, holidays and closures, 60-day horizon, no overlaps,
  cleaning buffers, per-room maximum length, quotas (10 upcoming, one whole day of 14.5 h a day), attendees, private bookings, approval above 12 people
  or in approval rooms, idempotent `requestKey`, optimistic locking with `If-Match`, a strict status model.
- **Recurring bookings** (daily or weekly, all-or-nothing or skip conflicts; change or cancel one, following or all).
- **Check-in** from 10 minutes before to 15 minutes after the start; no-shows are released automatically; end a meeting early.
- **Waitlist** with 30-minute offers; **notifications** in an inbox with preferences; **ICS** downloads and a private feed.
- **Admin**: floors, rooms and policies, maintenance blocks, closures, everyone's waitlist entries, users, roles and delegation,
  **permissions** for one person, and the **configuration** (booking rules, buildings, opening hours). **Reports** (utilization, no-shows,
  room-size fit, CSV) and an append-only **audit log** for admins and auditors, filtered by kind of event.
- **Help and support**: anyone signed in writes to the facility team (about a room, a booking, their account) and follows
  the answer; facility admins work from a **support inbox** (open and answered by default, closed on request), reply and close.
  Conversations are private to the person and the team, never deleted, and audited without their text.
- **Search by name or title** that forgives small typing mistakes.
- English and German UI, responsive down to 360 px, keyboard operable.

## Tests

New here? Take the [guided tour](TOUR.md) first, then read the [testing guide](TESTING-GUIDE.md) for how to
write your own tests against the app. Which layer covers which risk, and what is deliberately not tested: [TEST-STRATEGY.md](TEST-STRATEGY.md). Findings from
hands-on exploratory sessions, and the regression test each one led to: [EXPLORATORY.md](EXPLORATORY.md).

```sh
cd room-booking
../.venv/bin/python -m pytest -n auto                          # the whole suite in parallel, random order, every response checked against docs/openapi.json
../.venv/bin/python scripts/contract_coverage.py                # then: did every documented API operation get exercised?
../.venv/bin/python -m pytest --cov=booking --cov-report=json:../reports/coverage.json && ../.venv/bin/python scripts/coverage_report.py   # 8 named coverage measures (CI fails when statement coverage of booking/ is below 90 %)
../.venv/bin/python scripts/perf.py                             # NFR-03: 5 000 bookings, 20 rooms, 20 req/s for 30 s
../.venv/bin/python scripts/container_check.py                  # NFR-16: bookings survive replacing the container (needs Docker and the image, see Container)
../.venv/bin/python ../tools/verify.py --source . --adapter adapter.json --evidence ../../evidence-run1   # hackathon kit verifier
```

Test names carry requirement IDs (`test_br15_…`, `test_auth04_…`). Time-dependent rules are tested by moving the app clock,
never by sleeping.

### Browser tests (`e2e/`)

Playwright drives the floor view, the removed-bookings filter on All bookings, the WebMCP tools, help and
support from both sides, and the fixes from the exploratory sessions. It also
runs axe accessibility scans on every page and checks that the browser enforces the security headers. Everything runs in
Chromium; the browser tests also run in Firefox and WebKit (Safari's engine), where the first run found a real defect
(EXPLORATORY.md, E-13).

```sh
cd room-booking/e2e
npm ci && npx playwright install chromium     # once
npm test                                      # everything: generates the BDD specs, then runs both projects
npm run test:e2e                              # browser tests only;  npm run test:bdd  for the BDD scenarios only
npx playwright install firefox webkit && npm run test:cross-browser   # the browser tests in Firefox and WebKit
npx playwright show-report reports/html       # HTML report with traces of failures; JUnit is in reports/junit.xml
node scripts/negative-controls.mjs            # plants 44 defects one at a time and checks the suite catches each (an audit, on demand)
python ../scripts/check_docs.py               # checks the docs' links, test names and IDs against the code
python ../scripts/vetting.py check              # does a risky change have a record of its review? See VETTING.md
npm run tour-screenshots                      # retakes the pictures in TOUR.md from a real app run
npm run lint                                  # ESLint with the Playwright rules (no sleeps, no one-shot page reads)
```

- Every test starts its own app process (`run.py`) with a fresh `DATA_DIR`, the test API on and the clock frozen at
  Monday 2027-01-04 08:00, so tests share nothing and run in parallel. Retries are 0 and `test.only` fails the run.
  The app uses `../.venv` when it exists, else `$PYTHON`, else `python`.
- Setup data goes through the real API as seeded users (Bearer tokens from `/test/session`), never into the database
  directly, and every check that a write happened reads it back through a separate API client.
- **WebMCP.** No browser ships WebMCP by default yet, so `e2e/support/agent-polyfill.js` stands in for
  `navigator.modelContext` and plays the agent. The page is the tool server, and it is tested from both sides:
  - `webmcp-tools.spec.ts`, the page side: which tools each role gets, that every schema is well formed and its enums
    match the server's rooms and buildings, argument validation before any request, the MCP result shape, and that
    sign-out withdraws the tools through their `AbortSignal` with no duplicates on re-registration.
  - `webmcp-server.spec.ts`, the server side of each tool call: the session, CSRF token and user it runs as; replay
    and conflicts; nine booking rules, each with the same error code as a direct API call; approval; confirmation
    before cancel (and nothing sent when declined); a stale `If-Match`; someone else's booking; a tool kept after
    sign-out; an expired session; a forged auditor write; and markup in titles.
  - What this can't show: how a real browser's WebMCP host and a real agent behave. That still needs a manual check
    in a browser with WebMCP turned on.
- **Accessibility** (`a11y.spec.ts`): axe-core, WCAG 2.2 A/AA, on the sign-in page and every page an attendee, a
  facilitator and an auditor can open, with the demo data loaded, in German, at phone width and with dialogs open.
  A screen reader still has to be tried by a person.
- **Browser security** (`security.spec.ts`): an injected inline script, inline handler or foreign script is blocked
  by the CSP; the app can't be framed; the session cookie is HttpOnly and SameSite and never in page storage; a
  copied cookie stops working after sign-out; writes without the CSRF token, and forms posted from another site, store
  nothing; markup an admin puts in a room name is shown as text.
- **BDD** (`features/*.feature`, steps in `steps/`): 21 features, 100 scenarios in business language, among them booking a room, booking for someone else,
  booking rules, check-in and no-shows, boardroom approval, building closures, an AI agent booking for Ada, the
  floor plan, floors and rooms, the person who made a booking, the waitlist, and asking the facility team for help. People and rooms are named as the business names them ("Ada books Cedar today from 09:00 to 10:00").
  BDD covers acceptance only; rules and edge cases go deeper in pytest and the browser tests.
- Results and the defects the suite found: [e2e/RESULTS.md](e2e/RESULTS.md); older runs, with the planted-defect tables:
  [e2e/RESULTS-ARCHIVE.md](e2e/RESULTS-ARCHIVE.md).

## Notes for UI automation

The short version; [TESTING-GUIDE.md](TESTING-GUIDE.md) explains the approach with examples.

- Stable `data-testid` on every control, row and message (`search-date`, `room-row` with `data-room-id`, `book-room`,
  `book-dialog`, `book-dialog-error`, `booking-row` with `data-booking-id` and `data-version`, `schedule-free`, `toast`, ...).
  Inputs have real labels, so role and label locators work too.
- Routes are deep-linkable: `#/find`, `#/schedule?building=B-HQ&date=2027-01-05`, `#/week?room=R-CEDAR&date=…`,
  `#/bookings?view=past`, `#/approvals`, `#/admin?section=users`, `#/reports?kind=no-shows&from=…&to=…`, `#/audit`, `#/settings`.
- Skip the sign-in UI with `POST /api/v1/test/session {"username": "ada"}`: it sets the session cookie and returns a CSRF token and an API token.
- Control time with `POST /api/v1/test/clock` (`{"now": "2027-01-05T09:50"}` or `{"advanceMinutes": 30}`) and run jobs with
  `POST /api/v1/test/jobs/release-no-shows/run`. Read notifications with `GET /api/v1/test/outbox?recipient=ada`.
- Every API error carries a `requestId`, also echoed in the `X-Request-Id` header: log it in failing tests.
- **Floor view** (`#/floors?buildingId=B-HQ&date=…&start=09:00&end=10:00`): CSS 3D, no library. Each room is a
  `floor-room` button with `data-room-id`, `data-status` (`free`, `busy`, `closed`) and a full `aria-label`; tick
  `floors-flat` (or use a narrow viewport) for a 2D layout that is easier to screenshot-compare.
- **Admin lists** (`#/admin?section=floors|rooms|closures|waitlist|users|settings`): each has `<list>-count` ("Showing 2 of 9"),
  `<list>-filter-<name>` and rows `<list>-row`, where `<list>` is `floor`, `admin-room`, `closure`, `wait` or `user`.
- **Removed bookings** on All bookings are hidden by default: `all-show-removed` shows them, `all-hidden-removed`
  says how many are hidden, and `removed=shown` in the address keeps the choice.
- **WebMCP tools**: after sign-in the page registers `search_rooms`, `list_my_bookings`, `book_room`,
  `cancel_booking`, `open_floor_view` and `show_removed_bookings` (by role) on `navigator.modelContext` when the
  browser offers it. A test can provide its own `modelContext` before the page loads (Playwright `addInitScript`)
  that records the tools, then call `tool.execute(args)` and assert on the JSON in `content[0].text`. `<html
  data-webmcp="…">` lists what was registered. `cancel_booking` opens the `agent-confirm` dialog and waits for a person.

## Container

```sh
docker build -t room-booking room-booking
docker run -p 8765:8765 -v room-booking-data:/data room-booking
```

The image resets the fixture on first start only, binds `0.0.0.0` inside the container and never enables the test API.
The data lives on the volume: a new container on the same volume has the same bookings. A version with a different
database layout refuses to start on old data and asks for a reset, because there are no migrations.
Every night CI builds the image, checks that it serves, and runs `python scripts/container_check.py`, which replaces the
container and looks for the booking made before. It needs Docker, which the development machine doesn't have.

## Known gaps

No real identity provider, email or calendar integration (by design). No multi-process deployment: run one server per
`DATA_DIR`. Rooms cannot be moved to another room on an existing booking. See the 🟡 items in REQUIREMENTS.md.
