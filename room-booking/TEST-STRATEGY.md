# Test strategy: Room Booking

This app is a demo for test automation, so its own tests are part of the demo: each layer is there for a risk, and
each is shown to fail when the behaviour it checks breaks. Requirement IDs refer to [REQUIREMENTS.md](REQUIREMENTS.md);
recorded runs are in [e2e/RESULTS.md](e2e/RESULTS.md).

## Layers

| Layer | Where | Tool | Count | Cheapest place to catch |
|---|---|---|---:|---|
| API and rules | `tests/test_bookings.py`, `test_rooms.py`, `test_auth.py`, `test_time_based.py`, `test_workshops.py`, `test_platform.py`, `test_support.py`, `test_explore_fixes.py`, `test_tour.py` | pytest + FastAPI TestClient | 272 pytest cases in all (including parametrised ones; 32 for support, 4 for the exploratory fixes, 8 that keep TOUR.md true), run in random order and in parallel | Every booking rule (BR-*), roles and permissions, time-based rules with a moved clock, the hackathon workshop API |
| OWASP, server side | `tests/test_owasp.py` | pytest | 33 | Headers, CSRF, Host allow-list, mass assignment, limits, injection, error hygiene, rate limits (SEC-*) |
| API contract | `tests/test_contract.py`, the `api_contract` hook in `tests/conftest.py`, `docs/openapi.json` | pytest + jsonschema | 22, plus every response of every other pytest test | A response that changes shape: a missing, renamed or extra field, a wrong type or format, an undocumented status, an error without the Error body (API-11) |
| Process | `tests/test_process.py` | pytest, real `run.py` | 6 | Restart keeps data; reset only touches the marked fixture; the kit verifier passes |
| Browser | `e2e/tests/*.spec.ts` | Playwright, Chromium | 128 | The floor view, the removed filter, WebMCP tools (page and server side), help and support (both sides), the exploratory fixes, accessibility, browser-enforced security |
| BDD acceptance | `e2e/features/*.feature` | playwright-bdd | 36 scenarios (9 for support) | That the business rules hold end to end, in words a product owner can review |
| Load | `scripts/perf.py` | stdlib | 1 | NFR-03 latency with 5 000 bookings |
| Cross-browser | the same `e2e/tests/*.spec.ts` | Playwright, Firefox and WebKit | 128 each | What only another engine does differently: the first run found E-13, clicks landing on the wrong room in WebKit |
| Planted defects | `e2e/scripts/negative-controls.mjs`, weekly in CI | Node | 44 defects | That the browser and BDD tests go red when the code is wrong |
| Doc check | `scripts/check_docs.py`, every push | Python | 12 docs | That links, test names, requirement IDs and stated totals in the docs match the code |
| Test code lint | `e2e/eslint.config.mjs` | ESLint, eslint-plugin-playwright | all specs and steps | Sleeps, `networkidle`, missing `await`, one-shot page reads: the habits that make browser tests flaky |
| Burn-in | `.github/workflows/room-booking.yml` (`burn-in`) | Playwright `--repeat-each 10` | changed specs in a pull request, on Linux | A new or changed test that passes only most of the time |

## Risks and where they are covered

| Risk | Layers | Proof the tests can fail |
|---|---|---|
| Double booking, including cleaning buffers and retries | pytest (BR-10, BR-11, BR-20), BDD "Booking a meeting room", WebMCP server tests | `overlap-not-checked` caught by 4 tests |
| A rule is skipped: hours, weekends, horizon, capacity, duration | pytest, BDD "Booking rules" outline, WebMCP server tests (nine rules, same code as a direct API call) | pytest boundary tests; BDD outline checks each reason code |
| No-shows never released, or released bookings lost | pytest (CHK-*), BDD "Check-in and no-shows", removed-filter tests | `no-show-never-released` caught by 6 tests |
| Approval skipped or its outcome not told | pytest (BR-18), BDD "Approval for the boardroom" | `approval-skipped` caught by 7 tests |
| Removed bookings shown as live, or lost (soft delete) | removed-filter tests, BDD check-in, WebMCP `list_my_bookings` | `removed-shown-by-default`, `released-not-removed`, `list-ignores-include-removed` |
| An agent acts beyond the user's rights, or cancels without asking | WebMCP tool and server tests, BDD "An AI agent books for Ada" | 6 planted WebMCP defects, all caught |
| The page shows something the server didn't store | Browser tests read back through a separate API client | Every planted UI defect |
| Script injection, framing, session theft, CSRF | pytest OWASP, browser security tests | `csp-allows-inline-script`, `framing-allowed`, `cookie-readable-by-script` |
| Errors repeat caller input or reveal records the caller may not know about (API-09, API-10) | pytest OWASP (`test_sec_not_found_*`, `test_sec_unknown_*`, `test_sec_workshop_unknown_*`, `test_sec_field_paths_*`, a static check for `!r` in error messages) | 4 defects planted by hand on 2026-12-20 (echoed booking ID, echoed attendee ID, field filter removed, echoed session ID), each made a test fail; not yet in `e2e/scripts/negative-controls.mjs` |
| A support conversation leaks to other people, or a reply never reaches the person (SUP-02, SUP-06) | pytest `test_support.py`, browser `support.spec.ts`, BDD "Asking the facility team for help" | `support-others-can-read`, `support-reply-not-notified` |
| Support text runs as HTML, or a double submit makes two requests (SUP-09, SUP-01) | pytest, browser `support.spec.ts` | `support-message-as-html`, `support-new-key-per-submit` |
| What a person sees is wrong or stale: times in the wrong zone, offers that can't work, the previous user's data, old scripts (E-01..E-08) | browser `explore-fixes.spec.ts`, pytest `test_explore_fixes.py` | 7 planted defects, one per browser-visible finding; E-08 only by pytest |
| A date read the wrong way round: the page follows the browser's month-first order, or a typed date reaches the API unconverted or as a day that does not exist (VIEW-15, E-15) | browser `dates.spec.ts` (US-English browser, German UI, typing, paste, Backspace), BDD `dates.feature` | 6 planted defects `date-*`, each caught (3 to 72 failing tests) |
| A second admin answers without seeing the first answer (SUP-10) | pytest `test_sup10_*`, browser `support.spec.ts` "SUP-10" | `support-reply-without-version`, `support-ignores-version` |
| A browser engine behaves differently: clicks, frames, layout (E-13) | the browser suite in Firefox and WebKit (CI job `cross-browser`) | E-13 itself, found on the first run; `framing-allowed` checked by hand in all three engines |
| A response changes shape, or a private booking's details leak one field at a time (API-11, BK-09) | the contract check on every pytest response; `scripts/contract_coverage.py` in CI | `private-booking-leaks-attendees`, `room-capacity-renamed`, `error-loses-request-id`, `workshop-time-without-zone`: each caught by the contract check (2026-12-21); E-16 found on its first run |
| Tests that pass only in one order, or only alone | pytest-randomly (a new order every run, seed printed) and pytest-xdist (`-n auto`) in CI | found two: the contract and coverage files were written into the app folder while the kit verifier checked that it does not change |
| People excluded (keyboard, voice control, small targets) | axe on 23 page states, keyboard tests in the floor view | `tile-label-not-visible-text`, `small-checkboxes` |

## Coverage measures

"Coverage" alone says nothing: complete coverage is complete only against one chosen population of things to cover.
Kaner lists 101 such measures and calls the list incomplete
([Software Negligence and Testing Coverage](https://kaner.com/pdfs/negligence_and_testing_coverage.pdf)). Marick
warns against treating any of them as a target: a coverage tool shows where tests are weak, it cannot show code that
should exist and doesn't (faults of omission), and tests written only to raise a number add little
([How to Misuse Code Coverage](http://www.exampler.com/testing-com/writings/coverage.pdf)).

So this repository names every coverage figure by what it counts and over what, measures eight of them on every
pytest run with `scripts/coverage_report.py`, and gates only one (statement coverage, at 90 %, as before). The report
is written to `reports/coverage-report.md` and to the summary of each CI run.

| Measure | Counts | Over | Source of the data |
|---|---|---|---|
| Statement coverage | statements run at least once | executable Python statements in `booking/` (the server) | coverage.py under pytest |
| Branch coverage | branch outcomes taken at least once (each way out of an `if`, loop, `try`) | branch outcomes in `booking/` | coverage.py, `branch = true` in `.coveragerc` |
| Function coverage | functions and methods entered at least once | functions and methods in `booking/` | coverage.py JSON report |
| State coverage | statuses reached at least once | statuses of four state models: booking, waitlist entry, support request, workshop reservation | SQLite triggers in each test database (`tests/state_log.py`) |
| Transition coverage (0-switch) | single status changes made at least once | allowed changes in the same four models (booking: BR-23 plus the change rule) | the same triggers |
| API operation coverage | operations that returned a success status | operations in `docs/openapi.json` | the contract hook (`tests/contract_check.py`) |
| API response coverage | (operation, status code) pairs received | documented responses in `docs/openapi.json` | the contract hook |
| Requirement citation coverage | implemented requirements whose ID appears in an automated test file or test name | requirements marked ✅ in REQUIREMENTS.md | text search of `tests/`, `e2e/tests/`, `e2e/features/`, `e2e/steps/` |

What the first run found (2026-12-22, Python 3.13, 272 pytest tests): statement coverage 2 709 of 2 860 (94.7 %),
branch coverage 763 of 914 (83.5 %), function coverage 344 of 350 (98.3 %), state coverage 16 of 16, transition
coverage 16 of 18, API operation coverage 81 of 81, API response coverage 87 of 87, requirement citation coverage
125 of 157 (79.6 %). The two status changes no test makes are a booking cancelled while still pending approval
(pending → cancelled) and leaving the waitlist before an offer (waiting → left). Of the 32 uncited requirements,
VIEW-01 to VIEW-04 are recorded as checked by hand. A citation is a trace, not proof that the test checks the
requirement.

Not measured: planted-defect detection (44 defects, weekly, see
[TESTING-GUIDE.md](TESTING-GUIDE.md)), coverage of the browser JavaScript, data, timing, platform and usability
coverage, and faults of omission.

## Test data

- Each pytest test and each browser test or scenario gets its own database (`tmp_path` or its own `DATA_DIR`) and a
  frozen clock (Monday 2027-01-04 08:00, Harbour HQ time). Nothing is shared, so order doesn't matter, and CI
  checks that: pytest runs in a random order (pytest-randomly) on parallel workers (pytest-xdist).
- Setup goes through the API as seeded users, never straight into the database, so every rule applies to the setup
  too. Seed profiles (`empty`, `demo`, `busy-week`, `edge-cases`) give known starting points.
- Removal is a soft delete (cancelled, released, rejected rows stay). Tests check both: hidden where they should be,
  still there when asked for.

## Not tested

| What | Result |
|---|---|
| A real browser's WebMCP host with a real agent (the tests use a stand-in host) | `NOT RUN`: needs a browser with WebMCP enabled |
| Screen readers | `NOT RUN`: needs a person |
| A dynamic security scan (for example OWASP ZAP) | `NOT RUN` |
| Several app processes on one database | `N/A`: unsupported by design |
| Real email, identity provider or calendar sync | `N/A`: out of scope (REQUIREMENTS 2.3) |
