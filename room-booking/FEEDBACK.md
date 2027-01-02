# Feedback register

What the product owner asked for, which rule it became, and what proves it. One row per point, so nothing is lost between
a remark and a release. **Done** means: written in [REQUIREMENTS.md](REQUIREMENTS.md), built, and covered by tests that were
seen to fail when the behaviour was broken. Anything less is called **Partly** or **Open**, with the reason.

The doc check (`scripts/check_docs.py`) fails when a row names a requirement or test that does not exist, has no status,
or says Done without naming both.

## The product

| # | Asked for | Became | Proven by | Status |
| --- | --- | --- | --- | --- |
| 1 | Admins define floors, with a number and a name | ROOM-09 | `test_owner_rules.py`, `admin-panels.spec.ts`, `floors-and-rooms.feature` | Done |
| 2 | Admins manage rooms: ID, name, floor, size, notes | ROOM-01 | `test_owner_rules.py`, `admin-panels.spec.ts` | Done |
| 3 | Rooms have an active date range, from and to | ROOM-10 | `test_room_availability.py`, `room-availability.spec.ts`, `room-availability.feature` | Done |
| 4 | Rooms have an "available for booking" switch | ROOM-11 | `test_room_availability.py`, `room-availability.spec.ts`, `room-availability.feature` | Done |
| 5 | Book 07:00–21:30 in 15-minute steps, up to the whole day | ROOM-07, BR-15 | `test_owner_rules.py`, `admin-panels.spec.ts` | Done |
| 6 | A booking shows who booked it first; they can cancel it or end it sooner | BR-24, CHK-03 | `test_owner_rules.py`, `original-booker.feature` | Done |
| 7 | Admin lists show how many entries there are, also when filtered | VIEW-16, SUP-05 | `test_owner_rules.py`, `admin-panels.spec.ts` | Partly: maintenance blocks have no list, so no count |
| 8 | Admin actions are traceable; for a key: who issued it, when, and what it is | AUD-01 | `test_owner_rules.py`, `attendee-pages.spec.ts` | Done |
| 9 | Admins manage the waitlist; an entry has date, time and contact person | BR-25, NOTIF-06 | `test_owner_rules.py`, `admin-panels.spec.ts`, `waitlist.feature` | Done |
| 10 | No waitlist where a booking is not realistic | BR-26 | `test_room_availability.py`, `test_preconditions.py`, `room-availability.spec.ts` | Done |
| 11 | What happens down the chain when something is removed | ROOM-05, AUTH-06, AUTH-07 | `test_room_availability.py`, `test_preconditions.py`, `test_leavers.py`, `leavers.feature`, [the chain](FEATURE-MAP.md#down-the-chain-when-something-goes) | Done |
| 12 | Removed entries can be shown or hidden | VIEW-03a | `removed-filter.spec.ts` | Done |
| 13 | Dates as DD/MM/YYYY, and unusable input refused | VIEW-15 | `dates.spec.ts`, `dates.feature` | Done |
| 14 | Leave a message for the admins | SUP-01, SUP-05 | `test_support.py`, `support.spec.ts`, `support.feature` | Done |
| 15 | Separate pages for attendees and for the facility team | VIEW-01, VIEW-03 | `roles.spec.ts` | Done |
| 16 | WebMCP tools, with tests of the server side too | AGENT-01, AGENT-04 | `webmcp-tools.spec.ts`, `webmcp-server.spec.ts`, `agent.feature` | Partly: never tried in a browser with built-in WebMCP |
| 17 | 3D floor view | VIEW-08 | `floors.spec.ts`, `floor-view.feature` | Done |
| 18 | OWASP compliance | SEC-A01, SEC-API1 | `test_owasp.py`, `security.spec.ts`, the nightly ZAP scan | Partly: mapped to the OWASP lists and tested, but no independent audit; ZAP scans only as an admin |
| 19 | Find entries by name or title, forgiving small typing mistakes | SRCH-08 | `test_search.py`, `search.spec.ts`, `search.feature` | Done |
| 20 | The admin panel gives access to the configuration | CONF-01, CONF-02 | `test_configuration.py`, `configuration.spec.ts`, `configuration.feature` | Done |
| 21 | People can be given permissions to manage the objects | AUTH-08 | `test_permissions.py`, `permissions.spec.ts`, `permissions.feature` | Done |
| 22 | User management: see who the admins are and manage admin accounts | AUTH-09 | `test_accounts.py`, `accounts.spec.ts`, `accounts.feature` | Done |
| 23 | A vertical side menu, as there are many sections | VIEW-17 | `accounts.spec.ts` | Done |
| 24 | The menu and pages react correctly when permissions change | AUTH-10 | `test_permissions.py`, `live-permissions.spec.ts` | Done |
| 34 | Event types and categories in the log, for easier filtering | AUD-05 | `test_audit_events.py`, `audit-events.spec.ts`, `audit-log.feature` | Done |

## The tests and the project

| # | Asked for | Where | Status |
| --- | --- | --- | --- |
| 25 | Tests check that requirements are met, not only that bugs are caught | [TEST-STRATEGY.md](TEST-STRATEGY.md#what-makes-a-test-meaningful-here) | Partly: new tests are written from the requirement, and the 44 gaps a random sample of 300 small bugs showed are closed (replayed, e2e/RESULTS.md). A new sample on 2026-12-28 noticed 209 of 240 server bugs and 43 of 60 page bugs. Its 35 misses that somebody could notice are closed and replayed too; the other 13 change nothing, or only the demo data. That says nothing about bugs in no sample: a new one has to be drawn to see |
| 26 | Think a feature through before building it: objects, states, preconditions | [FEATURE-MAP.md](FEATURE-MAP.md), `test_preconditions.py`, `test_permissions.py`, `test_who_is_told.py` | Done |
| 27 | Planted defects are an audit on demand, not part of normal CI | `.github/workflows/negative-controls.yml` | Done |
| 28 | Coverage is always named, never a bare percentage | [TEST-STRATEGY.md](TEST-STRATEGY.md), `scripts/coverage_report.py` | Done |
| 29 | A repository description as a table of folders and files | [README, repository structure](../README.md#repository-structure) | Done |
| 30 | UML diagrams of the architecture | [ARCHITECTURE.md](ARCHITECTURE.md) | Done |
| 31 | Exercises and a start without installing anything | [EXERCISES.md](EXERCISES.md), `.devcontainer/` | Partly: the dev container is built in CI; opening it in a real codespace is not confirmed |
| 32 | All feedback in one place, documented, built and tested | this page | Done |
| 33 | Leave macOS out: the project is developed on Windows | NFR-10 in [REQUIREMENTS.md](REQUIREMENTS.md), [how to run it by hand](TESTING-GUIDE.md#only-the-macos-tests) | Done |
| 34 | A systematic way to vet changes: a checklist, and three reviewers for risky ones | [VETTING.md](VETTING.md), checked by `scripts/check_docs.py` | Done |
| 35 | Close the gaps that were found, by the random bugs and by the reviewers | `test_measured_gaps_4.py`, `test_measured_gaps_5.py`, `measured-gaps-4.spec.ts`, `measured-gaps-5.spec.ts`, `test_book_for_others.py`, `book-for-others.spec.ts`, `series-scope.spec.ts` | Done |
| 36 | No rule without a clear business value: nobody ends a right they did not grant; no rule of its own for what an admin books for someone | both dropped, questions 12 and 14 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions) | Done |
| 37 | Only assistants book for others; private titles hidden in the audit log; day and week view show whose meeting it is | AUTH-06, BR-17, CAL-01, CAL-03; `test_book_for_others.py`, `measured-gaps-5.spec.ts` | Done |
| 38 | Vetting is a step that runs, not a page to remember | [VETTING.md](VETTING.md), `scripts/vetting.py`, `test_scripts.py`, the "Static checks" job in CI | Done |
| 39 | No rooms limited to roles; keep "available for booking" | ROOM-07, ROOM-11, question 11 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions); `test_bookings.py`, `test_measured_gaps.py`, `approval.feature`, `agent.feature` | Done |
| 40 | The review that vetting asks for, on who gets which room | [VETTING.md](VETTING.md), E-67 to E-76 in [EXPLORATORY.md](EXPLORATORY.md) | Done |
| 41 | Only admins approve their own requests | BR-18, question 17 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions); `test_switched_off_rooms.py`, `switched-off-rooms.spec.ts`, `approval.feature` | Done |
| 42 | Future bookings in a room that is switched off get another room: people are told, rooms are suggested | ROOM-11, BR-13; done differently since row 45: they are moved for the people | Done |
| 43 | Why are requests for the next 24 hours rejected? Remove the rule | BR-18, question 16 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions); `test_bookings.py`, `test_approval_everywhere.py`, `approval.feature` | Done |
| 44 | The review that vetting asks for, on rows 41 to 43 | [VETTING.md](VETTING.md), E-77 to E-79 in [EXPLORATORY.md](EXPLORATORY.md) | Done |
| 45 | A room goes off limits from a date and time; confirmed bookings move to the best room first, then pending ones are cancelled with alternatives | ROOM-11, ROOM-05, ROOM-10, questions 18, 20 and 21 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions); `test_room_off_limits.py`, `switched-off-rooms.spec.ts`, `room-availability.feature` | Done |
| 46 | Keep approval simple: nobody approves their own request, and no extra rule for assistants | BR-18, question 19 in [REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions); nothing to build | Done |
| 47 | The review that vetting asks for, on rows 45 and 46 | [VETTING.md](VETTING.md), E-80 to E-87 in [EXPLORATORY.md](EXPLORATORY.md) | Done |
