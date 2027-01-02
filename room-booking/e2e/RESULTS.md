# Test results

What was run, when, where, and what came out, failures included. Only recorded runs: something that has not run says so.
Older entries are in [RESULTS-ARCHIVE.md](RESULTS-ARCHIVE.md), word for word. What is tested and why is in
[TEST-STRATEGY.md](../TEST-STRATEGY.md); faults found by hand are in [EXPLORATORY.md](../EXPLORATORY.md).

## Current state

As of 2027-01-02, version `af811f9` on the branch `room-off-limits`, not on `main` yet. No test failed.

| Check | Where | Result |
|---|---|---|
| pytest | CI, Ubuntu and Windows (Python 3.11), Ubuntu (Python 3.14) | 1 204 passed in each |
| Browser tests and BDD, Chromium | CI, Ubuntu and Windows | 538 passed in each |
| Browser tests, Firefox and WebKit | CI, Ubuntu | 876 passed |
| Docs, vetting record, API contract file, lint, types | CI, Ubuntu | passed |
| OWASP ZAP scan, load check, dependency audit, container (also: it keeps its data), dev container | CI, Ubuntu | passed |
| Burn-in of changed specs | CI | skipped: it runs on pull requests only |

Runs: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/53233649243), [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53233602137) (on `499bd06`, which differs only in VETTING.md).

Not part of every run, so their last result belongs to an older version:

| Check | Last run | Result |
|---|---|---|
| Random bugs, server | 2026-12-30, `45ba4e5` | 211 of 240 noticed ([details](#2026-12-30-a-fifth-random-sample-seed-5-on-new-bugs)) |
| Random bugs, pages | 2026-12-30, `45ba4e5` | 48 of 60 noticed (same place) |
| Planted-defect audit | 2026-12-23, `db6fe53`: [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51337017329) | all 44 defects and all 4 contract defects caught |
| macOS, by hand | 2026-12-27, `e528cf6`: [Apple silicon](https://github.com/altlv/test-automation-room-booker/actions/runs/52156848042), [Intel](https://github.com/altlv/test-automation-room-booker/actions/runs/52156851317) | 667 pytest, 320 browser and BDD passed on each |

What is not tested at all is listed in [TEST-STRATEGY.md](../TEST-STRATEGY.md#not-tested).

## Failures worth knowing

What went wrong in the tests or in CI, and what changed because of it. The dated entries are in the
[archive](RESULTS-ARCHIVE.md).

| Date | What failed | Cause | What changed |
|---|---|---|---|
| 2026-12-20 | A floor-view test, on Windows only, in the first CI run | The test read the page once, before the floors had arrived | It retries until they arrive; the rule is in [TESTING-GUIDE.md](../TESTING-GUIDE.md) |
| 2026-12-21 | A keyboard test, on macOS only | Tab was pressed before the floor's tiles existed | It waits for the page to settle |
| 2026-12-22 | The first ZAP scans | The scanner was signed out, by a mistake in its set-up | It counts the operations that answered with success: 73 of 73 in the first passing scan |
| 2026-12-23 | 1 of 540 in a burn-in | Another test's server took its port (E-25) | How a test gets its port |
| 2026-12-26 | The hackathon verifier, on Windows, in the nightly run | A database reset wrote to disk separately for each table | It writes once; pytest on Windows went from 10:06 to 4:00 in that run |
| 2026-12-24 to 27 | Several macOS jobs | GitHub had no free macOS machine; no test failed | macOS runs only on demand (NFR-10) |
| 2026-12-27 | The load check | Its script filled the rooms table by column position, and columns had been added (E-40) | The script, and a pytest test for it |
| 2026-12-28 | A new workshop test, 8 times in 40 | It pressed Reserve before the workshops were listed | It chooses a workshop first: 40 of 40 |
| 2026-12-20 to 28 | Nothing failed, but pytest took about 10 minutes on Windows in CI | Each test's database file went to the machine's slow system drive | Temporary files go to the other drive: 2 to 5 minutes |
| 2026-12-28 | A key test, once, in Firefox in CI | The button moved while it was clicked: a defect in the page (E-50) | The page holds still (VIEW-18), and a test watches every page while it loads |

## Defects the suite found in the app

| Date | Defect | Found by | Fix |
|---|---|---|---|
| 2026-12-20 | WCAG 2.5.3 Label in Name: a floor tile's accessible name ("Ember, 20 seats, Free") did not contain its visible text ("Ember 20"), so voice-control users could miss it | axe, `a11y.spec.ts` | The label now starts with the visible text: "Ember 20 seats, Free" |
| 2026-12-20 | WCAG 2.5.8 Target Size: the notification checkboxes in Settings were smaller than 24 px with too little space around them | axe, `a11y.spec.ts` | Checkboxes are 24 px |
| 2026-12-20 | With `prefers-reduced-motion: reduce`, the floor view kept its 3D transform; VIEW-08 requires the flat layout. The earlier hand check missed it | floors › reduced motion and small screens get the flat layout | `static/styles.css`: reduced motion now gets the same flat rules as small screens |

## 2027-01-02: a room goes off limits from a date and time, and a fifth review by three agents

Branch `room-off-limits`, on top of `2dbfed7`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1. What the reviewers found
is in [VETTING.md](../VETTING.md); E-80 to E-87 are fixed.

| Command | Before the review (`30fb61c`) | With the fixes |
|---|---|---|
| `pytest -n 4 --ignore=tests/test_process.py` | 1 167 passed in 106 s | 1 196 passed in 109 s |
| `pytest tests/test_process.py` | 8 passed in 64 s | 8 passed in 71 s |
| `npx playwright test --project=e2e --project=bdd` | 531 of 533 passed; the 2 that failed described the old rule and were updated | 538 passed (438 browser tests, 100 BDD scenarios) in 5.0 min. The run before it was interrupted when the computer went to sleep: 533 passed, and the 5 tests then running failed waiting for a page |
| `npm run typecheck`, `npm run lint` | types clean; lint not recorded | clean |
| Rules broken by hand, one at a time, in copies | 26 of 26 noticed (19 on the server, 7 on the pages) | 13 of 13 further ones noticed (9 on the server, 4 on the pages); unchanged copies passed |

The tests for E-81, E-83, E-84, E-85 and E-86 were written first: 9 failed before the fix.

## 2027-01-01: the 24-hour rule removed, and a fourth review by three agents

Branch `no-role-restriction`, on top of `546bed3`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1. What the reviewers found
is in [VETTING.md](../VETTING.md); E-77 to E-79 are fixed.

| Command | Before the review | With the fixes |
|---|---|---|
| `pytest -n 5 --ignore=tests/test_process.py` | 1 108 passed in 89 s | 1 127 passed in 107 s |
| `pytest tests/test_process.py` | 8 passed in 53 s | 8 passed in 50 s |
| `npx playwright test --project=e2e --project=bdd` | 527 passed in 4.2 min | 530 passed (432 browser tests, 98 BDD scenarios) in 4.3 min |
| `npm run typecheck`, `npm run lint` | clean | clean |
| Rules broken by hand, one at a time, in copies | 6 of 6 noticed | 15 of 15 noticed (12 on the server, 3 on the pages); unchanged copies passed |

The tests for E-77 and E-79 were written first: all 6 failed before the fix.

CI on `546bed3`: the [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53000747056) passed, all 9 jobs (1 115 pytest on Windows
and Ubuntu, 525 browser and BDD on Windows, 858 in Firefox and WebKit). The [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/53000742408) stopped at the vetting check, as they should,
because no review was on record. With the review and the fixes, on `96df54b`, everything passed: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/53194636014) (1 135 pytest, 530 browser and BDD), [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53194638992).

## 2026-12-31: approving your own request, and another room when one is switched off

Branch `no-role-restriction`, on top of `0c559c7`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Result |
|---|---|
| `pytest -n 5 --ignore=tests/test_process.py` | 1 106 passed in 114 s, beside the browser tests |
| `pytest tests/test_process.py` | 8 passed in 53 s |
| `npx playwright test --project=e2e --project=bdd` | 525 passed (429 browser tests, 96 BDD scenarios) in 4.7 min |
| Rules broken by hand, one at a time, in copies | 21 of 21 noticed (15 on the server, 6 on the pages); unchanged copies passed |

Afterwards one case was added to `test_scripts.py`, so there are 1 115 in all.

The three reviewers have not seen this change ([VETTING.md](../VETTING.md)). The vetting check let it pass at first, because of the
earlier review on the same branch; now the newest record counts, and the check fails until they have.

## 2026-12-31: no room limited to roles, and a third review by three agents

Branch `no-role-restriction`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1. `b0e9521` removes the restriction; the
reviewers worked on that. What they found is in [VETTING.md](../VETTING.md); E-67 to E-76 are fixed on top of it.

| Command | `b0e9521` | With the fixes |
|---|---|---|
| `pytest`, without `test_process.py` | 1 054 passed | 1 084 passed in 80 s |
| `pytest tests/test_process.py` | 8 passed | 8 passed in 48 s |
| `npx playwright test --project=e2e --project=bdd` | 508 passed | 519 passed (425 browser tests, 94 BDD scenarios) in 4.7 min |
| the five changed browser files, `--repeat-each=6` | not run | 384 of 384 passed |
| `npm run lint`, `npm run typecheck` | clean | clean |
| Rules broken by hand, one at a time, in copies | 7 of 7 noticed | 24 of 24 noticed (13 on the server, 11 on the pages); unchanged copies passed |

The tests for the attacker's findings were written first: all 11 failed on `b0e9521`.

CI on `b0e9521`: the vetting check stopped the main checks, as it should, because no review was on record. With the fixes, on `512f46a`, everything passed: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52865603830), [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52865607145).

## 2026-12-30: a second review by three agents, on the new permission and privacy rules

Branch `close-gaps`, on top of `7342edd`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1. What the reviewers found
is in [VETTING.md](../VETTING.md); E-62 to E-66 are fixed.

| Command | Result |
|---|---|
| `pytest -n 5`, without `test_process.py` | 1 051 passed in 92 s, while the browser tests ran; one test of `scripts/vetting.py` was added afterwards |
| `pytest tests/test_process.py`, afterwards | 8 passed in 50 s |
| `npx playwright test --project=e2e --project=bdd` | 508 passed (414 browser tests, 94 BDD scenarios) in 4.5 min |
| four changed files, `--repeat-each=6` | 264 of 264 passed; before the last correction on the server |
| `npm run lint`, `npx tsc --noEmit` | clean |
| 21 rules broken by hand, one at a time, in copies | 21 noticed (12 on the server, 9 on the pages); unchanged copies passed |

The first full run failed in `security.spec.ts`: the fix of E-64 told every employee who the auditors are. The fix was changed, not
the test.

## 2026-12-30: the 22 gaps of seed 5 closed, and three decisions of the owner built

Branch `close-gaps`, on top of `954d953`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Result |
|---|---|
| `pytest -n 5`, without `test_process.py` | 1 029 passed in 91 s, while the browser tests ran |
| `pytest tests/test_process.py`, afterwards | 8 passed in 49 s |
| `npx playwright test --project=e2e --project=bdd` | 500 passed (406 browser tests, 94 BDD scenarios) in 4.5 min |
| `npm run lint`, `npx tsc --noEmit`, `scripts/export_openapi.py --check` | clean |

**Put back or broken on purpose**, one at a time, in copies; the tests passed on an unchanged copy:

| What | Noticed |
|---|---:|
| The noticeable bugs of seed 5, server | 12 of 12. The 13th was in a switch of the user list that nothing could set; it was removed |
| The noticeable bugs of seed 5, pages | 9 of 9 |
| The new rules (AUTH-06, BR-17, CAL-01, CAL-03), broken by hand | 11 of 11 |

The first try of the page half proved nothing: a test also failed on the unchanged page, by one pixel, so every bug looked noticed.
Since then the proof starts with an unchanged copy. No new random sample was taken, so the scores below are from before these tests.

## 2026-12-30: a fifth random sample (seed 5), on new bugs

Branch `close-gaps`, version `45ba4e5`: after the gaps of seed 4 were closed. Windows 11, Python 3.14.7, Node 24.19,
Playwright 1.66.1. The computer did not sleep during the run.

| Bugs put into | Command | Noticed | 95 % interval |
|---|---|---:|---|
| the server (`booking/`), by pytest | `python scripts/mutation_test.py --sample 240 --seed 5 --workers 6` | 211 of 240 (87.9 %) | 83.2 to 91.5 % |
| the pages (`static/js/`), by Chromium and BDD | `node scripts/mutation-test.mjs --sample=60 --seed=5` | 48 of 60 (80.0 %) | 68.2 to 88.2 % |

The server is where it was; the pages went from 43 to 48, which can be chance. Closing the gaps of one sample removes those
gaps, and does not measurably move the next score.

The 41 misses, judged by reading the code. The 22 noticeable ones were closed the same day (below).

| | Server | Pages |
|---|---:|---:|
| Noticeable by a user, admin or script | 13 | 9 |
| Only the demo data | 7 | 0 |
| Only at one exact moment | 2 | 0 |
| Nobody would notice | 7 | 3 |

The noticeable ones, that is, what could break without a test failing:

- **Access and privacy:** a sign-in from before an account was deactivated could work again once it is reactivated (AUTH-07); the
  list of a person's own bookings could include other people's; the clean-up of old sessions could crash.
- **Audit log:** a new account, a new floor or a new calendar link could go unrecorded.
- **Lists and reports:** a report for one building could count others; the floor list could name the wrong building; the user list
  without its filter could show only people who left.
- **Refusals:** two support operations could accept unknown fields; a series of exactly 52 could be refused; the message for the
  daily limit could give wrong minutes.
- **Pages:** the "More" button of the audit log, the "ended early" note, the wording of search suggestions, the day the floor view
  opens on (two bugs), the message after rejecting a booking or saving a waitlist entry, messages that never go away, and the WebMCP tool for removed
  bookings dropping the other filters.

**The new browser tests, repeated:** 30 browser tests and 5 BDD scenarios, 6 times each with 5 workers: 210 of 210 passed (`--repeat-each=6`).

**CI on `45ba4e5`**, all green: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52784890333) and [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52784896946), 9 of 9 jobs. pytest took 6:32 on
Windows.

## 2026-12-30: a fourth random sample (seed 4), a review by three agents, and what both led to

Branch `close-gaps`. Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

**New random bugs, which no test was written for**, on version `cb967e7`:

| Bugs put into | Command | Noticed | 95 % interval |
|---|---|---:|---|
| the server (`booking/`), by pytest | `python scripts/mutation_test.py --sample 240 --seed 4 --workers 6` | 211 of 240 (87.9 %) | 83.2 to 91.4 % |
| the pages (`static/js/`), by Chromium and BDD | `node scripts/mutation-test.mjs --sample=60 --seed=4` | 43 of 60 (71.7 %) | 59.2 to 81.5 % |

Neither differs measurably from seed 3. The script said 212 for the server. The computer slept during the run, and one bug, in the demo
data, was "noticed" only by a test that starts the app; tried again, it passed, so it counts as missed.

Of the 29 misses on the server, 15 were judged noticeable by a user or admin, 7 change only the demo data, 4 matter only at one exact
minute, 3 not at all. The browser and BDD tests noticed 1 of those 15. Of the 17 on the pages 14 were judged noticeable.

**The review** ([VETTING.md](../VETTING.md)) found 11 defects in the app that every test had passed over: E-51 to E-61.

**Bugs put back or made on purpose**, one at a time, in copies:

| What | Noticed | Not noticed |
|---|---:|---|
| The 15 noticeable ones of seed 4, server | 15 | |
| All 17 of seed 4, pages | 14 | the 3 judged harmless |
| 20 broken rules, server, chosen by hand | 19 | 1 changes nothing (12 people never need approval). One of the 19 only after a stricter test |
| 8 broken rules, pages, chosen by hand | 7 | 1 changes nothing: the server drops an organizer from the invited |

| Command | Result |
|---|---|
| `pytest -n 9` | 1 017 passed in 88 s |
| `npx playwright test --project=e2e --project=bdd` | 488 passed (394 browser tests, 94 BDD scenarios) in 3.6 min |
| `npm run lint`, `npx tsc --noEmit`, `scripts/export_openapi.py --check` | clean |

## 2026-12-28: Windows in CI, data in the container, FastAPI 0.169.1, pages that hold still

**Why pytest was slow on Windows.** The same 948 tests on GitHub's Windows machines, Python 3.11, 4 workers, one change at a time
([first run](https://github.com/altlv/test-automation-room-booker/actions/runs/52327039119), [repeats](https://github.com/altlv/test-automation-room-booker/actions/runs/52330916260)). All passed.

| Setting | pytest time |
|---|---|
| As it was | 10:10, 11:25, 12:32, 10:09 |
| Without coverage | 10:24 |
| Python 3.14 | 14:50 |
| `PRAGMA synchronous = OFF` | 5:25 |
| Test files on the repository's drive, by `--basetemp` | 2:09, 5:12, 1:57, 1:48 |
| Test files on the repository's drive, by `TEMP` (chosen) | 4:57, 1:59, 1:57; in the nightly workflow 4:52 and 3:07 |
| Ubuntu, for comparison | 1:33 |

The browser tests got the same setting, without a clear gain: 9.0 minutes before; 6.0 and, with 23 more tests, 8.9 after.

**Data in the container (NFR-16).** `scripts/container_check.py` passed on the image. It failed, as it should, on an image that
resets at every start and on one that keeps its data outside the volume ([trial run](https://github.com/altlv/test-automation-room-booker/actions/runs/52328112138)).

**Buttons that jump (E-50).** `steady-pages.spec.ts` on the pages from before the fix: 4 of 21 failed (Settings, Find a room, Workshop
seats, audit log); after it, none. With the protection against a late first visit removed, one click on "new link" sent two requests, and its test failed.

Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1, FastAPI 0.169.1.

| Command | Result |
|---|---|
| `pytest -n 9` | 948 passed in 119 s |
| `npx playwright test --project e2e --project bdd` | 453 passed (364 browser tests, 89 BDD scenarios) |
| `npx playwright test steady-pages attendee-pages audit-events admin-panels gaps --project firefox --project webkit` | 190 passed |
| `npx playwright test attendee-pages -g VIEW-18 --project e2e --repeat-each 5`, after one test was replaced | 15 passed |

CI on `d33d1a0`, before the pages were fixed: [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52328398021), 681 passed and 1 failed in Firefox and WebKit, which led to E-50.
CI on `9e40230`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52333415060) passed; [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52333420076), all 9 jobs passed.

## 2026-12-28: three dependency updates, and the docs compared with the code

FastAPI 0.168.4, typescript-eslint 8.77.0 and version 2 of the dev container's Node feature, applied together. Local: Windows 11,
Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 5`, with the browser tests running beside it | local | 947 passed, 1 failed: `test_hackathon_verifier_passes` checks that the app folder does not change, and the browser tests write into it |
| `pytest -n 8`, on its own | local | 948 passed in 104 s |
| `npx playwright test --project e2e --project bdd` | local | 430 passed |
| `npm run lint`, `tsc`, `export_openapi.py --check` | local | clean |

The comparison found 13 stale statements that a script can find (database version, code files missing from the architecture page,
ranges of rule numbers); `check_docs.py` now looks for these on every push, and reports all 13 when run on the documents from before.
Other stale statements (opening hours, number of roles, the accepted coverage gaps) were found by reading, and only reading would
find them again.

## 2026-12-28: the gaps of the third sample closed, and kinds of event in the audit log (AUD-05)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 9 --cov=booking` | local | 948 passed in 106 s |
| `npx playwright test --project e2e --project bdd` | local | 430 passed (341 browser tests, 89 BDD scenarios) |
| `npx playwright test audit-events measured-gaps-3 audit-log --project=e2e --project=bdd --repeat-each 6` | local | 156 passed |
| `npx playwright test audit-events measured-gaps-3 --project=firefox --project=webkit` | local | 44 passed |

Under pytest: statement coverage of `booking/` 3 329 of 3 354, branch coverage of `booking/` 1 058 of 1 078, documented API operations with a
success 89 of 89.

**The 48 misses of seed 3, put back one at a time into today's code, on temporary copies:**

| | Missed then | Noticed now | Still not noticed |
|---|---:|---:|---|
| Server | 31 | 20 | 11: four change only the demo data; the others change nothing a person would see (for example one second more in `Retry-After`, or a check that another check repeats) |
| Pages | 17 | 15 | 2: no difference on the page |

This shows that these gaps are closed, not how many others there are; that takes a new sample. The most serious one: a calendar link that listed
everybody's bookings would have passed every test (now `tests/test_calendar_link.py`). The app itself was right.

Chosen by hand for the new parts: 6 broken rules of the calendar link, 9 of the kinds of event on the server and 9 on the page. All 24 are noticed; one
of them (the internal name shown while the page loads) only after a stricter test.

Found on the way: E-49 and E-50 (EXPLORATORY.md). And one unstable new test: repeated, the workshop test failed 8 times in 40, because it pressed Reserve
before the workshops were listed. It now chooses a workshop first, as a person does: 40 of 40.

CI on `b2b8287`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52247846073) passed (948 pytest, 430 browser and BDD; burn-in skipped, it runs on pull requests only);
[nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52247849818), all 9 jobs passed (Windows: 948 and 430; Firefox and WebKit: 682; ZAP scan, load check, dependency audit, containers).

## 2026-12-28: a third random sample (seed 3)

New random bugs, which no test was written for, one at a time on temporary copies. Windows 11, Python 3.14.7, Node 24.19.

| Bugs put into | Command | Version | Noticed | 95 % interval |
|---|---|---|---:|---|
| the server (`booking/`), by pytest | `python scripts/mutation_test.py --sample 240 --seed 3` | `4d6e10f` | 209 of 240 (87.1 %) | 82.2 to 90.7 % |
| the pages (`static/js/`), by Chromium and BDD | `node scripts/mutation-test.mjs --sample=60 --seed=3` | `65e885b` | 43 of 60 (71.7 %) | 59.2 to 81.5 % |

For comparison, each a different sample of a different version:

| | Seed 1 (2026-12-26) | Seed 2 (2026-12-27) | Seed 3 |
|---|---:|---:|---:|
| Server | 209 of 240 | 195 of 240 | 209 of 240 |
| Pages | 25 of 60 | 35 of 60 | 43 of 60 |

The pages have improved: the intervals of seed 1 (30 to 54 %) and seed 3 do not overlap. For the server no change is shown. Of the 48
misses roughly 30 look like something a user or admin could notice (15 on the pages, about as many on the server); this is a first
reading of the code, not a measurement. Closed later the same day, see above.

CI on `4c6c336` (AUTH-10): [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52184577695) passed (892 pytest, 404 browser and BDD); [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52184580775),
all 9 jobs passed (Windows: 892 and 404; Firefox and WebKit: 638).

## 2026-12-28: an open page follows a change of rights (AUTH-10)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 6` | local | 892 passed in 145 s, with a measurement running beside it |
| `npx playwright test --project e2e --project bdd` | local | 404 passed (319 browser tests, 85 BDD scenarios) |
| `npx playwright test live-permissions --project=e2e --repeat-each 6` | local | 78 passed |

Proof that the new tests can fail, chosen by hand: of 12 broken page behaviours 9 were noticed at first. Two more are since there is a
test for somebody who just sits on the page; the twelfth makes no difference. The first version of the feature did nothing at all because
of a forgotten import; `npm run lint` now covers the app's pages and finds that.

CI on the commit before, `65e885b`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52176821259) passed (889 pytest, 391 browser and BDD);
[nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52176824375), all 9 jobs passed (Windows: 889 and 391; Firefox and WebKit: 612).
