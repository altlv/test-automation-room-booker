# Test strategy: Room Booking

This app is a demo for test automation, so its own tests are part of the demo: each layer is there for a risk, and
each is shown to fail when the behaviour it checks breaks. Requirement IDs refer to [REQUIREMENTS.md](REQUIREMENTS.md);
recorded runs are in [e2e/RESULTS.md](e2e/RESULTS.md).

## Layers

| Layer | Where | Tool | Count | Cheapest place to catch |
|---|---|---|---:|---|
| API and rules | `tests/test_bookings.py`, `test_rooms.py`, `test_auth.py`, `test_time_based.py`, `test_workshops.py`, `test_platform.py`, `test_support.py`, `test_explore_fixes.py`, `test_tour.py`, `test_coverage_gaps.py`, `test_malformed_input.py`, `test_scripts.py`, `test_requirements.py`, `test_owner_rules.py`, `test_room_availability.py`, `test_preconditions.py`, `test_search.py`, `test_leavers.py`, `test_permissions.py`, `test_who_is_told.py`, `test_configuration.py`, `test_measured_gaps.py`, `test_measured_gaps_3.py`, `test_calendar_link.py`, `test_audit_events.py`, `test_accounts.py`, `test_book_for_others.py`, `test_measured_gaps_4.py`, `test_measured_gaps_5.py`, `test_private_bookings.py`, `test_approval_everywhere.py`, `test_room_access_review.py`, `test_switched_off_rooms.py`, `test_approval_switch_review.py`, `test_room_off_limits.py` | pytest + FastAPI TestClient | 1204 pytest cases in all (including parametrised ones; 58 for rooms that go off limits, 15 for what the fourth review found, 11 for moving a booking and approving your own request, 32 for acting for someone else, 25 for the gaps of the fourth random sample, 8 for what a calendar link holds, 19 for the kinds of audit event, 13 for accounts, 103 for who may do what, 60 for who is told, 23 for the configuration, 73 for the measured gaps, 48 for search by name, 6 for people who leave, 108 in the precondition grid, 33 for room availability and the chain, 79 for the owner's other decisions of 2026-12-27, 31 from the requirement checks, 57 from the coverage report, 32 for support, 4 for the exploratory fixes, 8 that keep TOUR.md true), run in random order and in parallel | Every booking rule (BR-*), roles and permissions, time-based rules with a moved clock, the hackathon workshop API |
| OWASP, server side | `tests/test_owasp.py` | pytest | 33 | Headers, CSRF, Host allow-list, mass assignment, limits, injection, error hygiene, rate limits (SEC-*) |
| API contract | `tests/test_contract.py`, the `api_contract` hook in `tests/conftest.py`, `docs/openapi.json` | pytest + jsonschema | 22, plus every response of every other pytest test | A response that changes shape: a missing, renamed or extra field, a wrong type or format, an undocumented status, an error without the Error body (API-11) |
| Process | `tests/test_process.py` | pytest, real `run.py` | 8 | Restart keeps data; two servers share nothing; reset only touches the marked fixture; the kit verifier passes |
| Browser | `e2e/tests/*.spec.ts` | Playwright, Chromium | 438 | Rooms that go off limits from a date and time, rooms that need approval, decisions on what the page showed, private bookings, the page gaps of the fifth random sample, booking for someone else, a whole series at once, the page gaps of the fourth random sample, pages that hold still while they load, The kinds of event in the audit log, the page gaps of the third random sample, rights that change while the page is open, accounts, the menu, permissions, configuration, search by name, room dates and the booking switch, the admin lists (floors, rooms, waitlist, counts), the original booker, the floor view, the day view and My bookings, a 360 px phone, the removed filter, WebMCP tools (page and server side), help and support (both sides), the exploratory fixes, accessibility, browser-enforced security |
| BDD acceptance | `e2e/features/*.feature` | playwright-bdd | 100 scenarios (9 for support) | That the business rules hold end to end, in words a product owner can review |
| Dynamic security scan | `scripts/zap_scan.py`, nightly | OWASP ZAP in Docker | 81 of the 90 documented operations (not the test API, nor the call that would sign the scanner out) | What a generic attacker's tool finds in the running app: injection, missing headers, a weak content policy (E-23). Not business rules or who may do what; pytest covers those |
| Load | `scripts/perf.py` | stdlib | 1 | NFR-03 latency with 5 000 bookings |
| Container | `scripts/container_check.py`, nightly | stdlib and Docker | 1 | NFR-16: bookings on a volume survive replacing the container, and a container without that volume doesn't have them |
| Cross-browser | the same `e2e/tests/*.spec.ts` | Playwright, Firefox and WebKit | 438 each | What only another engine does differently: E-13, clicks landing on the wrong room in WebKit, and E-18, a keyboard click treated as a mouse click |
| Planted defects | `e2e/scripts/negative-controls.mjs`, an audit run on demand, not in normal CI | Node | 44 defects | That the browser and BDD tests go red when the code is wrong |
| Doc check | `scripts/check_docs.py`, every push | Python | 18 docs | That links, test names, requirement IDs and stated totals in the docs match the code; that the feature map explains every reason a slot cannot be booked, every feedback row has a status, every vetting record answers all eight questions, the README's structure is complete, and the architecture page names every module, table and the current schema version |
| Vetting check | `scripts/vetting.py check`, every push to `main` and every pull request | Python | 1 | That a change to the files deciding permissions, sign-in, privacy or the database has a record of what three reviewers found |
| Lint | `e2e/eslint.config.mjs`, `e2e/eslint.pages.mjs` | ESLint, eslint-plugin-playwright | all specs and steps, and the app's pages (undefined names, such as a forgotten import) | Sleeps, `networkidle`, missing `await`, one-shot page reads: the habits that make browser tests flaky |
| Burn-in | `.github/workflows/room-booking.yml` (`burn-in`) | Playwright `--repeat-each 10` | changed specs in a pull request, on Linux | A new or changed test that passes only most of the time |

## What makes a test meaningful here

Two questions, answered separately, because neither answers the other:

1. **Is what it expects right?** The expected result comes from [REQUIREMENTS.md](REQUIREMENTS.md) (or, for shapes and
   status codes, the published API contract), never from what the app returned. The test names the requirement. Where
   none is written, the rule is written down first and marked for the owner to confirm (REQUIREMENTS.md, open question
   6), or left untested and listed (question 7). `tests/test_requirements.py`, `e2e/tests/roles.spec.ts`,
   `attendee-pages.spec.ts` and `facilitator-pages.spec.ts` were written this way on 2026-12-26 and found five places
   where the app broke its own requirements (EXPLORATORY.md, E-26 to E-30), which 611 passing tests had not.
2. **Would it notice if the app stopped doing that?** Random small bugs are put into a copy of the app and the tests
   run against each: `scripts/mutation_test.py` for `booking/`, `e2e/scripts/mutation-test.mjs` for the page. Both are
   audits run by hand, never in CI. Results, with their error margins, are in [e2e/RESULTS.md](e2e/RESULTS.md).

Neither shows that the requirements themselves are complete or what people need; exploratory sessions and the owner's
review are for that.

## Risks and where they are covered

| Risk | Layers | Proof the tests can fail |
|---|---|---|
| A rule holds in one feature and is forgotten in another (E-34 to E-37) | pytest `test_preconditions.py`: every reason a slot cannot be booked against every way of getting one ([FEATURE-MAP.md](FEATURE-MAP.md)) | On the code before the fixes it failed for the removed room, the closure and the maintenance block; a new reason without a row fails it too |
| Somebody can do more, or less, than they were given (AUTH-08) | pytest `test_permissions.py`: every API operation as every kind of person; browser `permissions.spec.ts`; BDD `permissions.feature` | 13 defects broken by hand on 2026-12-27, all noticed; an operation without a rule fails the first test |
| An account stays open to someone who should be out, or no admin is left (AUTH-07, AUTH-09) | pytest `test_accounts.py`, `test_leavers.py`; browser `accounts.spec.ts`; BDD `accounts.feature`, `leavers.feature` | 12 server and 11 page defects (menu included) broken by hand on 2026-12-27, all noticed |
| An open page shows rights somebody no longer has, or hides new ones (AUTH-10) | browser `live-permissions.spec.ts` | 12 defects broken by hand on 2026-12-28: 9 noticed at first, 2 more after a test for somebody who just sits there, 1 makes no difference |
| Somebody who must know is not told, or somebody else is (NOTIF-01) | pytest `test_who_is_told.py`: every event against exactly who is told | Its first run found E-41; a new type without a row fails it |
| A changed rule does not hold, is lost at a restart, or breaks what was agreed (CONF-01, CONF-02) | pytest `test_configuration.py`, browser `configuration.spec.ts`, BDD `configuration.feature` | 14 server and 8 page defects broken by hand on 2026-12-27, all noticed |
| Something is removed and what depends on it is left behind | pytest `test_room_availability.py` (the chain: room, dates, person) | 30 server rules broken by hand on 2026-12-27, all noticed |
| Search shows what a person may not read, or guesses too freely (SRCH-08, BR-17) | pytest `test_search.py`, browser `search.spec.ts` with the same examples, BDD `search.feature` | 23 server rules and 12 page behaviours broken by hand on 2026-12-27 (with AUTH-07); 4 were missed at first and the tests improved |
| Double booking, including cleaning buffers and retries | pytest (BR-10, BR-11, BR-20), BDD "Booking a meeting room", WebMCP server tests | `overlap-not-checked` caught by 4 tests |
| A rule is skipped: hours, weekends, horizon, capacity, duration | pytest, BDD "Booking rules" outline, WebMCP server tests (nine rules, same code as a direct API call) | pytest boundary tests; BDD outline checks each reason code |
| No-shows never released, or released bookings lost | pytest (CHK-*), BDD "Check-in and no-shows", removed-filter tests | `no-show-never-released` caught by 6 tests |
| Approval skipped or its outcome not told | pytest (BR-18), BDD "Approval for the boardroom" | `approval-skipped` caught by 7 tests |
| Removed bookings shown as live, or lost (soft delete) | removed-filter tests, BDD check-in, WebMCP `list_my_bookings` | `removed-shown-by-default`, `released-not-removed`, `list-ignores-include-removed` |
| An agent acts beyond the user's rights, or cancels without asking | WebMCP tool and server tests, BDD "An AI agent books for Ada" | 6 planted WebMCP defects, all caught |
| The page shows something the server didn't store | Browser tests read back through a separate API client | Every planted UI defect |
| Script injection, framing, session theft, CSRF | pytest OWASP, browser security tests | `csp-allows-inline-script`, `framing-allowed`, `cookie-readable-by-script` |
| Malformed input crashes the app (E-22) | pytest `test_malformed_input.py` (every field of every operation), the ZAP scan (fails on any 500) | 14 of its tests failed on the code before the fix |
| The security scan sees nothing and reports all clear | the scan fails when an operation never answered with success, or the app answered 500; pytest `test_the_security_scan_fails_when` and a dry run of its requests | its first run was signed out and failed for that reason; `--self-check` plants an SQL injection and a missing header, both found |
| Errors repeat caller input or reveal records the caller may not know about (API-09, API-10) | pytest OWASP (`test_sec_not_found_*`, `test_sec_unknown_*`, `test_sec_workshop_unknown_*`, `test_sec_field_paths_*`, a static check for `!r` in error messages) | 4 defects planted by hand on 2026-12-20 (echoed booking ID, echoed attendee ID, field filter removed, echoed session ID), each made a test fail; not yet in `e2e/scripts/negative-controls.mjs` |
| A support conversation leaks to other people, or a reply never reaches the person (SUP-02, SUP-06) | pytest `test_support.py`, browser `support.spec.ts`, BDD "Asking the facility team for help" | `support-others-can-read`, `support-reply-not-notified` |
| Support text runs as HTML, or a double submit makes two requests (SUP-09, SUP-01) | pytest, browser `support.spec.ts` | `support-message-as-html`, `support-new-key-per-submit` |
| What a person sees is wrong or stale: times in the wrong zone, offers that can't work, the previous user's data, old scripts (E-01..E-08) | browser `explore-fixes.spec.ts`, pytest `test_explore_fixes.py` | 7 planted defects, one per browser-visible finding; E-08 only by pytest |
| A date read the wrong way round: the page follows the browser's month-first order, or a typed date reaches the API unconverted or as a day that does not exist (VIEW-15, E-15) | browser `dates.spec.ts` (US-English browser, German UI, typing, paste, Backspace), BDD `dates.feature` | 6 planted defects `date-*`, each caught (3 to 72 failing tests) |
| A second admin answers without seeing the first answer (SUP-10) | pytest `test_sup10_*`, browser `support.spec.ts` "SUP-10" | `support-reply-without-version`, `support-ignores-version` |
| A browser engine behaves differently: clicks, frames, layout (E-13) | the browser suite in Firefox and WebKit (CI job `cross-browser`) | E-13 itself, found on the first run; `framing-allowed` checked by hand in all three engines |
| A response changes shape, or a private booking's details leak one field at a time (API-11, BK-09) | the contract check on every pytest response; `scripts/contract_coverage.py` in CI | `private-booking-leaks-attendees`, `room-capacity-renamed`, `error-loses-request-id`, `workshop-time-without-zone`: each caught by the contract check (2026-12-21); E-16 found on its first run |
| Tests that pass only in one order, or only alone | pytest-randomly (a new order every run, seed printed) and pytest-xdist (`-n auto`) in CI | found two: the contract and coverage files were written into the app folder while the kit verifier checked that it does not change |
| A phone user cannot reach part of a page (NFR-09, E-17) | browser `phone-layout.spec.ts`: every page of `ada` and `fran` at 360 px | 4 defects planted by hand on 2026-12-22, each caught |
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
| Requirement citation coverage | implemented requirements whose ID appears in an automated test or check; those only checked by hand are counted separately | requirements marked ✅ in REQUIREMENTS.md | text search of `tests/`, `e2e/tests/`, `e2e/features/`, `e2e/steps/` and the three app checks in `scripts/` (`perf.py`, `export_openapi.py`, `contract_coverage.py`) |

What the first run found, and what followed (all 2026-12-22, all under pytest):

| Measure | First run (Python 3.13, 272 tests) | After the gap tests (Python 3.13, 323 tests) | After the requirement triage (Python 3.14, 330 tests) |
|---|---:|---:|---:|
| Statement coverage of `booking/` | 2 709 of 2 860 | 2 788 of 2 860 | 2 787 of 2 856 |
| Branch coverage of `booking/` | 763 of 914 | 849 of 914 | 853 of 914 |
| Function coverage of `booking/` | 344 of 350 | 350 of 350 | 350 of 350 |
| State coverage, four models | 16 of 16 | 16 of 16 | 16 of 16 |
| Transition coverage (0-switch), four models | 16 of 18 | 18 of 18 | 18 of 18 |
| API operation coverage | 81 of 81 | 81 of 81 | 81 of 81 |
| API response coverage | 87 of 87 | 87 of 87 | 87 of 87 |
| Requirement citation coverage | 125 of 157 | 126 of 157 | 153 of 157, the other 4 checked by hand |

Python 3.14 counts four statements fewer in the same code, so compare statement figures only within one version. The
two status changes no test made at first (pending → cancelled, waiting → left) now have tests. Of the uncited
requirements, some were cited all along and the report misread the test names (`test_api03_…`), most had a test that did
not name them, and nine got new tests (BR-03, CAL-02, CAL-04, CAL-06, NFR-09, NOTIF-05, TEST-04, TEST-06, TEST-08, and
the closure and series boundaries below). Writing them found two defects, E-17 and E-18
([EXPLORATORY.md](EXPLORATORY.md)). VIEW-01 to VIEW-04 are recorded as checked by hand. A citation is a trace, not
proof that the test checks the requirement.

Not measured: planted-defect detection (an audit run on demand, see
[TESTING-GUIDE.md](TESTING-GUIDE.md)), coverage of the browser JavaScript, data, timing, platform and usability
coverage, and faults of omission.

## Coverage gaps: tested and accepted

On 2026-12-28 branch coverage of `booking/` under pytest is 1 058 of 1 078. The 20 branch outcomes no test takes are listed
here, each with the reason it is accepted, so the next reader can disagree with a reason instead of guessing. Line numbers
move; function names are given instead. `test_no_operation_answers_500_to_a_malformed_value` sends hostile values to every
field of every operation. It runs most of the input checks, but only proves that the answer is not a 500, not that the
message names the right field.

**Type and shape checks on input (7).** Each refuses a malformed request with `VALIDATION_ERROR`, before anything is
stored. They matter to someone calling the API directly; the neighbouring checks on the same fields are tested.

| Where | Not tested |
|---|---|
| Rooms and buildings (`rooms.py`, 3) | building name or address that is not text; opening hours that are not a pair; a yes/no policy that is neither |
| Bookings (`bookings.py`, 1) | `private` that is not a boolean, on change |
| Users (`users.py`, 1) | `active` that is not a boolean |
| Notification preferences, support inbox (1 each) | a body that is not an object; an unknown topic filter |

**Test-only hooks (4).** `set_clock` with minutes that are not a whole number; `Clock.advance` on a real, unfrozen
clock; the contract's `KeyError` for an operation without a response schema (it stops a developer, and
`test_api11_every_operation_has_a_response_contract_and_none_is_stale` guards the same thing); the second read of the
cached OpenAPI document.

**Start-up code (1).** `_json_logger` when the handler is already there.

**Code nothing can reach today, kept on purpose (3).** `UserService.authenticate` refuses a session and an API key of an
inactive user, because `load_actor` finds nobody. Deactivation deletes the sessions and revokes the keys (AUTH-07), so this
never runs; if one ever survived, it is what refuses it.

**An admin's own password (1).** An admin who gives themselves a new password on the Users page gets no message about it.

**Search for another time (1).** It runs out of steps only in a building open 00:00 to 24:00, for a search from midnight;
tried by hand on 2026-12-22, it gives the right answer (no suggestion).

**Seed calendar helpers (3).** Skipping weekends and holidays in `next_weekday`, `busy_week` and `edge_cases` depends on
the day the demo data is loaded; the tests load it on one fixed Monday.

**Looked unreachable, but was not.** Two branches were first taken for dead code and turned out to guard real cases,
so they have tests instead: a closure must keep a meeting that was checked in early and has not started
(`test_clos03_a_meeting_checked_in_early_is_kept_although_it_has_not_started`; without the check, creating the closure
fails with an error), and a series may end exactly on the last bookable day
(`test_rec01_a_series_may_run_up_to_the_last_bookable_day_but_not_past_it`).

**Finding.** A CSV report without rows had no header row either (E-19, fixed on 2026-12-22).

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
| macOS, automatically | Left out on purpose: the project is developed on Windows (NFR-10), and GitHub often had no free macOS machine, so the nightly run failed without a failing test. Can be started by hand ([TESTING-GUIDE.md](TESTING-GUIDE.md#only-the-macos-tests)); it last passed on 2026-12-27, on macOS 15 (e2e/RESULTS.md) |
| The ZAP scan as an employee or signed out, `/docs`, and code that runs only in the browser | `NOT RUN`: it attacks the API as an administrator and reads the pages it can link to |
| Several app processes on one database | `N/A`: unsupported by design |
| Real email, identity provider or calendar sync | `N/A`: out of scope (REQUIREMENTS 2.3) |
