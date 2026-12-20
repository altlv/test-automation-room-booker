# Browser test results

Recorded runs only. CI has not run this suite yet (nothing is pushed).

The runs below were made before this project became a standalone repository, in the fork
`altlv/atd-2026-completion-theater-hackathon` on branch `feature/room-booking`; commit IDs in them refer to that
fork. The first run in this repository is at the end of the "Latest" section.

This repository was published as one squashed commit. Commit IDs named in the runs from 2026-12-20 and 2026-12-21
belong to the local history before the squash and do not exist on GitHub; the files they describe are the ones
published.

## Latest: tour and testing guide added (2026-12-21)

In this repository's working copy, before committing the tour, the testing guide and SECURITY.md. Local Windows 11
Home (10.0.26300), Python 3.14.7 (new `.venv` from `requirements-dev.txt`), Node v24.19.0, Playwright 1.63.0
(Chromium). Not a fresh clone.

| Step | Result |
|---|---|
| `python -m pytest --cov=booking` | PASS: 246 passed (8 new in `tests/test_tour.py`), coverage 94 % |
| `npm run typecheck` | PASS |
| `npm test` | PASS: 158 passed (122 browser, 36 BDD) |
| `npm run diagrams` | PASS: 13 rendered, files unchanged |
| `npm run tour-screenshots` | PASS: 10 screenshots |
| The tour's start commands, run in PowerShell as written | PASS: clock at 2027-01-04 08:30 UTC (09:30 Berlin) |
| The tour walked by hand in the browser (stops 5, 6 and 8) | PASS, after one fix: moving the clock a day ends the session, so stop 8 now says to sign in again |

## Fresh clone, every README command (2026-12-20)

A new clone of commit `c510957` (branch `feature/room-booking`), a new `.venv` from `requirements-dev.txt`, `npm ci`,
then the README's commands in order. Local Windows 11 Home (10.0.26300), Python 3.14.7, Node v24.19.0, Playwright
1.63.0 (Chromium). 18:33–18:40 UTC.

| Step (README command) | Result |
|---|---|
| `python -m pytest` | PASS: 238 passed, 110 s |
| `python -m pytest --cov=booking` (CI threshold 90 %) | PASS: 238 passed, coverage 94 % |
| `tools/verify.py` (hackathon kit) | PASS: AC-02 to AC-08; AC-01 is a manual UI check the kit always reports as NOT RUN; source unchanged |
| `run.py --reset --profile demo`, `run.py`, then by hand with the real sign-in | PASS: health ok (schema 4); scripts sent with `Cache-Control: no-cache`; `bo` sees only his own demo request, gets `SUPPORT_REQUEST_NOT_FOUND` for Ada's, creates one (201) |
| `npm ci`, `npx playwright install chromium`, `npm run typecheck` | PASS |
| `npm test` (browser and BDD) | PASS: 150 passed, 0 failed, 0 skipped, 1.7 min; `reports/junit.xml` and `reports/html/` written |

Per spec: `floors` 10, `removed-filter` 7, `webmcp-tools` 19, `webmcp-server` 27, `a11y` 23, `security` 11, `support` 9,
`explore-fixes` 9, BDD 8 features with 35 scenarios.

CI has still not run: the branch is not pushed.

## First run in the standalone repository (2026-12-20)

A new clone of `main` at `6a56f0d` (into `C:\rbd-clean`, a short path under Windows' 260-character limit), a new
`.venv`, `npm ci`, then the root README's commands. Local Windows 11 Home, Python 3.14.7, Node v24.19.0, Playwright
1.63.0 (Chromium), 19:30–19:37 UTC.

| Step | Result |
|---|---|
| `pytest` | PASS: 238 passed |
| `pytest --cov=booking` | PASS: 238 passed, coverage 94 % |
| `tools/verify.py` | PASS: AC-02 to AC-08, source unchanged (AC-01 is the kit's manual UI check) |
| `run.py --reset --profile demo`, `run.py`, by hand with the real sign-in | PASS: health ok, schema 4, `no-cache` on scripts, support permissions as specified |
| `npm ci`, Chromium install, `npm run typecheck`, `npm run diagrams` | PASS: 13 diagrams rendered, identical to the committed SVGs |
| `npm test` | PASS: 158 passed (122 browser, 36 BDD), 0 failed, 0 skipped |

The first attempt, at `3e89476`, failed one test: the hackathon verifier could not find `tools/adapter.example.json`,
which the move to this repository had left out. `6a56f0d` adds it; this run is after the fix.

## Earlier suite run

2026-12-20, local Windows 11 Home (10.0.26300), Node v24.19.0, Playwright 1.63.0 (Chromium 1243), Python 3.14.7 in
`../.venv`, default workers. Command: `npx playwright test`.

| Spec | Tests | Result |
|---|---:|---|
| `floors.spec.ts` | 10 | PASS |
| `removed-filter.spec.ts` | 7 | PASS |
| `webmcp-tools.spec.ts` | 19 | PASS |
| `webmcp-server.spec.ts` | 27 | PASS |
| `a11y.spec.ts` | 23 | PASS (after the two fixes below) |
| `security.spec.ts` | 11 | PASS |
| BDD: 7 features (`features/`) | 26 scenarios | PASS |
| **Total** | **123** | **PASS**: `npm test`, both projects, 1.2 min wall time (2026-12-20, after the accessibility fixes) |

One unexplained failure: in one full run, `webmcp-tools › without WebMCP in the browser nothing is registered and
Settings says so` failed once. Its error was overwritten by the next run before it was read. It then passed in 252
repeated runs (`--repeat-each 6` on the WebMCP and accessibility specs, under full parallel load). It is not
quarantined. If it fails again, the HTML report keeps the trace.

## Negative controls

Three runs on the same machine, 19 defects in total, 0 gaps. Run 1: 2026-12-20 12:36 UTC, the 11 defects below the
line. Run 2, later the same day: the 5 security and accessibility defects at the end (`csp-allows-inline-script`
alone first; the other four after a line-ending fix in the script). Run 3: the 3 server business-rule defects at
the very end, with the BDD project included, to prove the scenarios fail when a rule breaks. Runs 1 and 2 had no BDD
project yet. Command: `node scripts/negative-controls.mjs`. Each defect was planted in the
app's real files, the whole suite ran, and the file was restored. Gaps: 0.

| Defect | What it breaks | Tests that failed | First failing test |
|---|---|---:|---|
| `cancel-without-asking` | cancel_booking skips the person's confirmation | 6 | webmcp-server › cancel_booking asks the person through requestUserInteraction, then cancels with the version it read |
| `cancel-without-if-match` | cancel_booking sends no If-Match version | 2 | same test (the If-Match header check) |
| `write-tools-for-everyone` | book/cancel tools registered for auditors too | 2 | webmcp-server › the auditor has no write tools, and the server refuses an auditor write even if one were forged |
| `no-unregister-on-sign-out` | sign-out does not abort the tools' signal | 3 | webmcp-server › a tool reference kept after sign-out is refused by the server |
| `no-argument-validation` | execute() skips the schema check | 6 | webmcp-tools › bad arguments are refused with every problem listed, before any request reaches the server |
| `list-ignores-include-removed` | list_my_bookings always hides removed bookings | 1 | webmcp-server › list_my_bookings returns exactly the server's list for this user |
| `booked-shown-as-closed` | floor view colours booked rooms as unavailable | 2 | floors › a room booked on the server shows as busy and cannot be clicked into a booking |
| `busy-tile-opens-dialog` | clicking a disabled tile still opens the booking dialog | 1 | same test |
| `reduced-motion-keeps-3d` | reduced motion keeps the 3D transform | 1 | floors › reduced motion and small screens get the flat layout without opting in |
| `removed-shown-by-default` | All bookings shows removed bookings by default | 5 | removed-filter › hidden by default: only live bookings are listed |
| `released-not-removed` | released bookings are not treated as removed | 1 | same test |
| `csp-allows-inline-script` | the page CSP allows inline script | 2 | security › an injected inline script does not run |
| `framing-allowed` | X-Frame-Options and frame-ancestors removed | 2 | security › another page cannot frame the app |
| `cookie-readable-by-script` | the session cookie is not HttpOnly | 1 | security › the session cookie is HttpOnly and SameSite |
| `tile-label-not-visible-text` | the floor tile label no longer starts with its visible text | 3 | a11y › ada on #/floors |
| `small-checkboxes` | checkboxes below the 24 px target size | 1 | a11y › ada on #/settings |
| `overlap-not-checked` | the server stops checking for overlapping bookings (BR-10) | 4 | BDD › Back-to-back bookings are fine, overlapping ones are not; BDD › Ember needs 15 minutes of cleaning; 2 WebMCP server tests |
| `no-show-never-released` | the no-show job never releases anything (CHK-02) | 6 | BDD › Nobody checks in, so the room is released; BDD › A facilitator sees the released booking only when asking; 4 removed-filter tests |
| `approval-skipped` | bookings that need approval become active at once (BR-18) | 7 | BDD › An assistant's booking waits for approval and is approved; BDD › A rejected booking keeps the reason; 5 other tests |

Only one test each catches `list-ignores-include-removed`, `busy-tile-opens-dialog`, `reduced-motion-keeps-3d` and
`released-not-removed`. That's enough to fail the run, but those behaviours have no second line of defence.

### Run 4: help and support, and the exploratory fixes

2026-12-20 18:30 UTC, same machine, the 13 defects added with SUP and the E-01..E-07 fixes, whole suite (browser and
BDD) per defect. Command: `node scripts/negative-controls.mjs <13 ids>`. Result: 12 caught, **1 gap**.

| Defect | What it breaks | Tests that failed | First failing test |
|---|---|---:|---|
| `support-others-can-read` | anyone signed in can open any support request | 2 | support › someone else's request cannot be opened, and only facility admins have the inbox |
| `support-closed-accepts-messages` | a closed request still takes messages | 1 | BDD › A closed request takes no more messages |
| `support-closed-shown-by-default` | the inbox lists closed requests by default | 3 | support › waiting requests are listed oldest first; closed ones are hidden, counted, and shown on request |
| `support-reply-not-notified` | the requester is not told about a reply | 2 | support › a reply and a close from the inbox reach the requester |
| `support-message-as-html` | message text is rendered as HTML | 1 | support › markup and line breaks are shown as text, never as HTML |
| `support-new-key-per-submit` | a double submit makes two requests | 1 | support › sending twice from one dialog makes one request |
| `find-default-in-the-past` | Find a room always opens at 09:00 | 1 | explore-fixes › at 09:30 office time the search starts at 09:45-10:45 |
| `stamps-in-browser-time` | date-times in the browser's time zone | 1 | explore-fixes › the header clock, notifications and the audit log all say 08:00, not 16:00 |
| `reminder-raw-path` | the reminder carries a raw path again | **0: gap** | — (pytest caught it; no browser test looked at a reminder) |
| `check-in-always-offered` | Check in offered outside the window | 1 | explore-fixes › before the window the row says when it opens |
| `sign-out-keeps-drafts` | sign-out leaves the draft in the page | 1 | explore-fixes › a booking draft, the colleague list and the menu are gone after sign-out |
| `admin-menu-overflows` | the menu scrolls sideways at 1024 px | 1 | explore-fixes › every menu item is inside the window |
| `audit-shows-ids` | the audit log shows user IDs | 1 | explore-fixes › the Who column shows the display name |

**The gap, closed.** A new test, explore-fixes › "the reminder reads as a sentence and links to My bookings", sends a
real reminder and reads it on the page. Its first run failed for a second reason: the reminder goes out at 09:45, but
check-in opens at 09:50, so "check in from My bookings" sent people to a page where they could not check in yet. The
reminder now says when check-in opens. Re-run of `reminder-raw-path` alone, 2026-12-20, same machine: caught by 1 test.

Ten of these defects were caught by exactly one browser test each. That fails the run, but leaves no second line of
defence for the page-only fixes. **Run 5** (2026-12-20, same machine, the 10 defects, whole suite) after adding a
second test behind each, each written to fail on a different path than the first:

| Defect | Second test (new) | Tests that failed |
|---|---|---:|
| `support-closed-accepts-messages` | support › the requester's own client posts to the closed request and gets 409 | 2 |
| `support-message-as-html` | support › markup a person wrote reaches the admin as text | 2 |
| `support-new-key-per-submit` | support › if the answer to Send is lost on the network, sending again makes no second request | 2 |
| `find-default-in-the-past` | explore-fixes › in the afternoon (14:07 gives 14:15-15:15) | 2 |
| `stamps-in-browser-time` | explore-fixes › a support conversation is in office time too (Tokyo browser) | 2 |
| `reminder-raw-path` | BDD › The reminder says when check-in opens | 2 |
| `check-in-always-offered` | explore-fixes › the reminder test (its "Check-in from 09:50" line) | 2 |
| `sign-out-keeps-drafts` | explore-fixes › a half-written support message does not survive sign-out | 2 |
| `admin-menu-overflows` | explore-fixes › at 800 px every menu item is inside the window | 2 |
| `audit-shows-ids` | explore-fixes › the auditor sees names too, also for support actions | 2 |

Result: all 10 caught by 2 tests each. Afterwards, on the same machine: `npm test` 158 passed (122 browser, 36 BDD),
`pytest` 238 passed.

## Defects the suite found in the app

| Date | Defect | Found by | Fix |
|---|---|---|---|
| 2026-12-20 | WCAG 2.5.3 Label in Name: a floor tile's accessible name ("Ember, 20 seats, Free") did not contain its visible text ("Ember 20"), so voice-control users could miss it | axe, `a11y.spec.ts` | The label now starts with the visible text: "Ember 20 seats, Free" |
| 2026-12-20 | WCAG 2.5.8 Target Size: the notification checkboxes in Settings were smaller than 24 px with too little space around them | axe, `a11y.spec.ts` | Checkboxes are 24 px |
| 2026-12-20 | With `prefers-reduced-motion: reduce`, the floor view kept its 3D transform; VIEW-08 requires the flat layout. The earlier hand check missed it | floors › reduced motion and small screens get the flat layout | `static/styles.css`: reduced motion now gets the same flat rules as small screens |

## Not covered

- A real browser WebMCP host and a real agent: `support/agent-polyfill.js` stands in for both. Needs a manual check
  in a browser with WebMCP enabled.
- A screen-reader session (NVDA, JAWS or VoiceOver): `NOT RUN`. axe finds only part of what WCAG asks for.
- A dynamic security scan (for example OWASP ZAP) against the running app: `NOT RUN`.
- Firefox and WebKit: `NOT RUN`.
