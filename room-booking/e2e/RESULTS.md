# Browser test results

Recorded runs only.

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

## 2026-12-27: accounts, admins and a side menu (AUTH-09, VIEW-17)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 6` | local | 889 passed in 145 s, with a measurement running beside it |
| `npx playwright test --project e2e --project bdd` | local | 390 of 391 passed. The side menu had made the day view narrower, and the booker's name no longer fitted (E-32's test) |
| The same for `admin-panels attendee-pages calendar-views phone-layout a11y accounts`, after the fix | local | 90 passed |

Proof that the new tests can fail, one break at a time on temporary copies, chosen by hand: 12 of 12 server rules, 11 of 11 page behaviours.

CI on the commit before, `4d6e10f`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52173960145) passed (874 pytest, 375 browser and BDD);
[nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52173963143), all 9 jobs passed (Windows: 874 and 375; Firefox and WebKit: 586).

## 2026-12-27: permissions, configuration, two more grids, and the measured gaps (v3.4)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local | 874 passed in 107 s |
| `npx playwright test --project e2e --project bdd` | local | 369 passed (287 browser tests, 82 BDD scenarios), before the layout fix below |
| `npx playwright test configuration a11y phone-layout permissions --project=e2e` | local | 65 passed, after it, with 5 browser tests added; a sixth, for closures, passed on its own |
| `python scripts/coverage_report.py` | local | branch coverage of `booking/` under pytest 1 044 of 1 064; requirement citation 169 of 169 |

**The gaps of the last random sample (seed 2) replayed.** All 70 bugs that had got past the tests were put back, one at a time on
temporary copies, some by hand where the line had changed:

| | Server | Pages |
|---|---:|---:|
| Got past the tests on 2026-12-27 (morning) | 45 | 25 |
| Noticed now | 29 | 21 |
| Still not noticed: makes no difference to a user, or only to the demo data | 16 | 3 |
| No longer in the code, or no written rule (REQUIREMENTS.md, question 7) | 0 | 1 |

This shows that these gaps are closed, not that there are no others: only a new sample can say something about that.

**Proof that the new tests can fail**, one break at a time, chosen by hand: 30 of 31 server rules and 12 of 13 page behaviours. The server
miss cannot happen (switching off a mandatory notification is refused earlier). The page miss was real: a dialog that did not show a
person's permissions would have removed them on saving; it has a test now, and is noticed.

Looking at the page found what no test had: the booking rules ran together in one line (E-43). A test measures it now.

## 2026-12-27: search by name, and when somebody leaves (SRCH-08, AUTH-07)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local | 667 passed in 76 s |
| `npx playwright test --project e2e` | local | 249 passed |
| `npx playwright test --project bdd` | local | 71 passed |
| `python scripts/coverage_report.py` | local | branch coverage of `booking/` under pytest 997 of 1 022; requirement citation 166 of 166 |
| `python scripts/perf.py --seconds 30` | local | within the 200 ms budget; 95th percentile: room search 26 ms, booking 23 ms, misspelled booking search 104 ms, with 5 000 bookings. One laptop run |

Proof that the new tests can fail, one break at a time on temporary copies, chosen by hand: of 23 broken server rules 21 were
noticed at first, of 12 broken page behaviours 10. The four misses were weak tests: two examples that passed for another
reason, a search whose result another filter gave anyway, and a message checked for its text but not for being visible.
After improving them, all four are noticed, and so is a 13th page break added then.

CI on the commit before, `da791b3`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52148511230) passed (614 pytest, 304 browser and
BDD). In the [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52148514313) 10 of 11 jobs passed, Windows and macOS among them (614 and
304 on each) and Firefox and WebKit (484). The load check failed before it measured anything: its script fills the rooms
table by column position, and that commit had added columns (E-40). Fixed here, with a pytest test that fails in that case.

CI on this commit, `6e5a5ec`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52152210148) passed (667 pytest, 320 browser and BDD).
In the [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52152213125) 10 of 11 jobs passed: browser and BDD on Windows and macOS (320
each), pytest on Windows (667), Firefox and WebKit (498), and the load check (misspelled booking search 79 ms at the 95th
percentile). pytest on macOS did not run: GitHub had no free macOS machine, twice. Its last run there was on `da791b3` (614 passed).

macOS mode of the nightly workflow, first tried on `e528cf6`, which changed only the workflow and the documentation:

| macOS | pytest | Browser and BDD | Run |
|---|---|---|---|
| 15, Apple silicon (`macos-15`) | 667 passed | 320 passed | [52156848042](https://github.com/altlv/test-automation-room-booker/actions/runs/52156848042) |
| 15, Intel (`macos-15-intel`) | 667 passed | 320 passed | [52156851317](https://github.com/altlv/test-automation-room-booker/actions/runs/52156851317) |
| `macos-latest` (26, Apple silicon) | not run: no free machine | not run: no free machine | [52156854508](https://github.com/altlv/test-automation-room-booker/actions/runs/52156854508) |

The other 9 jobs of that last, complete nightly run passed.

After macOS was left out (`d6d8d20`): [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52164041164), all 9 jobs passed; [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52164044138) passed (667 pytest, 320 browser and BDD).

## 2026-12-27: room dates, booking switch, and the precondition grid (v3.3)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local | 614 passed in 77 s |
| `npx playwright test --project e2e --project bdd` | local | 304 passed (242 browser tests, 62 BDD scenarios) |
| `npx playwright test room-availability admin-panels --project=firefox --project=webkit` | local | 32 passed |
| `python scripts/coverage_report.py` | local | branch coverage of `booking/` under pytest 977 of 1 000; requirement citation 164 of 164 |

An earlier pytest run had 1 failure: `test_hackathon_verifier_passes` checks that the app folder does not change, and the
browser tests were writing generated files into it at the same time. Run alone, and in the full run above, it passes.

Proof that the new tests can fail, one break at a time on temporary copies: `test_room_availability.py` with
`test_preconditions.py` noticed 30 of 30 broken server rules, `room-availability.spec.ts` 12 of 12 broken page behaviours.
Chosen by hand, so they say nothing about the rest of the app. The waitlist part of the grid was also run against the code
before the fixes (`b01e038`): it failed for the removed room, the closure and the maintenance block. The new doc checks
were seen to fail for 6 of 6 planted mistakes. The planted-defect audit and the random sample were not run.

## 2026-12-27: the owner's decisions (v3.2)

Branch `admin-floors-waitlist`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local | 492 passed in 66 s |
| `npx playwright test --project e2e --project bdd` | local | 291 passed (235 browser tests, 56 BDD scenarios) |
| `python scripts/coverage_report.py` | local | branch coverage of `booking/` under pytest 949 of 972; requirement citation 161 of 161 |

First CI runs, on the commit before the E-33 fix: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52097096530) passed; the [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52097099098) failed in
one of 11 jobs. On Windows 290 of 291 browser and BDD tests passed; AUD-01 found that "New token" on Settings did nothing
until the page had loaded (E-33). After the fix, with a test that holds the page's first answer back: 292 passed locally
(236 browser tests, 56 BDD scenarios), and that test fails on the old page.

CI after the fix, commit `e23bf04`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52098818337) passed (492 pytest, 292 browser and BDD). In the
[nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52098820978) 10 of 11 jobs passed, browser and BDD on Windows and macOS among them. pytest on macOS did not run: GitHub had
no free macOS machine, twice. It passed on macOS (492) on the commit before, `de00f84`.

One earlier pytest run had 1 failure: `test_hackathon_verifier_passes` checks that the app folder does not change, and
the tour pictures were being retaken into it at the same time. Run alone, it passes.

Proof that the new tests can fail, by breaking one rule at a time on temporary copies: `tests/test_owner_rules.py` noticed
32 of 32 broken server rules, `admin-panels.spec.ts` with `explore-fixes.spec.ts` 17 of 17 broken page behaviours. These
were chosen by hand for the new rules, so they say nothing about the rest of the app. The Cancel gap found on 2026-12-26 is
one of them. No random sample has been taken since.

## 2026-12-26 and 27: tests written from the requirements, and how many random bugs they notice

Branch `requirement-tests`, commit `ad47ecf`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local | 414 passed in 72 s |
| `npx playwright test --project e2e --project bdd` | local | 266 passed |
| Main checks | CI | passed; burn-in skipped (pull requests only): [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51986020530) |
| Nightly (Windows, macOS, Firefox, WebKit, ZAP, dev container, load check) | CI | all 11 jobs passed: [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51986023515) |

Random bugs noticed (`python scripts/mutation_test.py --sample 240 --seed N`, pytest only;
`node scripts/mutation-test.mjs --sample=60 --seed=N`, Chromium and BDD only), each on this machine:

| Code | Seed 1, before the new tests | Seed 2, after them |
|---|---|---|
| Server, `booking/` | 209 of 240 (95 % interval 82 % to 91 %) | 195 of 240 (76 % to 86 %) |
| Pages, `static/js/` | 25 of 60 (30 % to 54 %) | 35 of 60 (46 % to 70 %) |

**This does not show an improvement.** The samples are different bugs, and each change is within what chance alone can
produce. What is shown: the new tests notice 41 of the 44 real gaps from seed 1 when those bugs are put back.

The 70 misses of seed 2, judged by reading the code (a judgement, not a measurement):

| | Server | Pages |
|---|---|---|
| No user would notice | 13 | 5 |
| Demo data only | 6 | - |
| No written rule | - | 2 |
| Real gaps, still open | 26 | 18 |

The server's 26 were not tried against the browser tests, which may notice some. One page gap was confirmed separately:
with the cancel request removed from the Cancel dialog, all 266 browser and BDD tests pass.

## 2026-12-26: nightly failure on Windows, and the fix

The scheduled nightly run on `main` (`bce8058`) failed: [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51917750531). On Windows, 382 pytest cases
passed and `test_hackathon_verifier_passes` failed, because two database resets took longer than the verifier's 20
seconds. A reset wrote to disk separately for each of 26 tables and indexes; it now does so once. (The scheduled run of
2026-12-25 was red only because GitHub had no free macOS machine: [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51752470559).)

After the fix, branch `fix-slow-reset`, commit `b46cdfb`:

| Command | Where | Result |
|---|---|---|
| `pytest -n auto` | CI, Windows, Python 3.11 | 383 passed in 4:00 (2026-12-26 before the fix: 10:06) |
| `pytest -n auto` | CI, Ubuntu (Python 3.11 and 3.14) and macOS | 383 passed in each |
| `pytest -n 8` | local, Windows 11, Python 3.14.7 | 383 passed in 60 s (before: 82 s) |
| `npx playwright test --project e2e --project bdd` | local; CI on Ubuntu, Windows and macOS | 228 passed in each; Windows CI took 2.9 minutes (8.7 on 2026-12-24) |
| `npm run test:cross-browser` | CI | 366 passed |
| ZAP scan, dev container, load check, dependency audit, container build | CI | passed |

CI runs: [gate](https://github.com/altlv/test-automation-room-booker/actions/runs/51939877764), [nightly](https://github.com/altlv/test-automation-room-booker/actions/runs/51939874761).

## 2026-12-24: exercises with solutions, and the Codespaces start

Branch `exercises-codespaces`, commit `2a38cee`. Local: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1.

| Command | Where | Result |
|---|---|---|
| `pytest -n 8` | local; CI on Ubuntu, Windows and macOS (Python 3.11) and Ubuntu (Python 3.14) | 383 passed in each |
| `npx playwright test --project e2e --project bdd` | local; CI on Ubuntu and Windows | 228 passed in each |
| The same on macOS | CI, second try (the first never got a machine) | 228 passed |
| `npm run test:cross-browser` | CI | 366 passed |
| Burn-in: `npx playwright test exercise-solutions --project e2e --repeat-each 10` | local | 50 passed |
| Dev container: build, start the app, run the exercise solutions in it | CI | passed; not yet tried in a real codespace |
| ZAP scan, load check, dependency audit, container build | CI | passed |

CI runs: [gate](https://github.com/altlv/test-automation-room-booker/actions/runs/51574064831), [nightly](https://github.com/altlv/test-automation-room-booker/actions/runs/51574060531). Each solution with a planted defect was run
with that defect on and failed: `overlap-not-checked` (5, 10, 12), `no-show-never-released` (6),
`support-others-can-read` (7), `approval-skipped` (8). Exercises 4 and 11 were broken by hand, as they describe.

The three workflows on `main` after the merge of 2026-12-23 (`db6fe53`) also passed: [gate](https://github.com/altlv/test-automation-room-booker/actions/runs/51336984837),
[nightly](https://github.com/altlv/test-automation-room-booker/actions/runs/51337012109) (macOS browser tests on the second try) and the planted-defect audit
([run](https://github.com/altlv/test-automation-room-booker/actions/runs/51337017329)), which caught all 44 defects and all 4 contract defects.

## 2026-12-23: burn-in before merging to main

Environment: Windows 11, Python 3.14.7, Node 24.19, Playwright 1.66.1 (Chromium). `coverage-gaps` never had a pull
request, so its burn-in ran here instead of in CI. Commit IDs from that branch named below are squashed on `main`.

| Command | Result |
|---|---|
| Burn-in: the 5 changed specs, `npx playwright test <specs> --project e2e --repeat-each 10`, first run | 539 of 540 passed; one test lost its server (E-25, a fault in the test setup) |
| The same after the fix | 540 passed |
| `pytest -n 8` after the fix | 367 passed |
| `npx playwright test --project e2e --project bdd` after the fix | 221 passed |

The new pytest case fails on the launcher from before the fix.

## OWASP ZAP scan added; E-22, E-23 and E-24 fixed (2026-12-22)

Branch `coverage-gaps`. ZAP needs Docker, so it ran only in GitHub Actions (Ubuntu, Python 3.11, ZAP image `d0fa70b1d435`),
started by hand through *Planted defects (audit, on demand)*, part `zap`. The nightly workflow that will run it every
night `NOT RUN` yet: GitHub starts it only once it is on `main`. Local: Windows 11, Python 3.14.7, Node v24.19.0,
Playwright 1.66.1.

| ZAP scan of the app, `scripts/zap_scan.py` | Requests | Operations that answered with success | Result |
|---|---:|---:|---|
| [51153572576](https://github.com/altlv/test-automation-room-booker/actions/runs/51153572576), `08eb210` | 37 036 | 9 of 73 | FAIL: the scanner was signed out (a mistake in its set-up); Medium alert, inline styles allowed (E-23) |
| [51154841127](https://github.com/altlv/test-automation-room-booker/actions/runs/51154841127), `7c8ed3d` | 38 671 | 73 of 73 | FAIL: two new alerts, checked and found harmless (`ACCEPTED` in the script gives the reasons); the check led to E-24 |
| [51156555200](https://github.com/altlv/test-automation-room-booker/actions/runs/51156555200), `d46463d` | 38 071 | 73 of 73 | PASS: no 500, no alert that was not accepted |

The first run of all, 51152307022 on `cb4d12c`, was signed out too and could not count its successes.
`scripts/zap_scan.py --self-check` found the planted SQL injection and the missing header in each of the four runs.

| Other checks | Where | Result |
|---|---|---:|
| `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json`, on `d46463d` | local, and CI [51156560156](https://github.com/altlv/test-automation-room-booker/actions/runs/51156560156) | 366 passed |
| Statement and branch coverage of `booking/` under pytest | local; CI | 2 815 of 2 853, 880 of 906; 2 819 of 2 857, 880 of 906 |
| Chromium browser tests and BDD scenarios | local on `7c8ed3d`, CI on `d46463d` | 221 passed (178 + 43) |
| Firefox and WebKit | local on `7c8ed3d` | 356 passed (178 each) |
| New tests against the code before each fix | local | E-22: 14 of 14 failed; E-23: both failed; E-24: 2 of 4 failed (the line breaks; the other two were refused already) |

## Coverage report crashed when piped on Windows, fixed (2026-12-22)

Local Windows 11, Python 3.14.7; branch `coverage-gaps`. `scripts/coverage_report.py` could not print ✅ to a pipe or a
file on Windows and exited with 1, the code for a failed gate. It now always writes UTF-8.

| Check | Command | Result |
|---|---|---:|
| New test against the script before the fix | `pytest tests/test_scripts.py` | 1 failed (`UnicodeEncodeError`) |
| pytest, after the fix | `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json` | 337 passed |
| The report, piped | `scripts/coverage_report.py --min-statement 90` | exit code 0; statement coverage of `booking/` 2 778 of 2 845, branch coverage 845 of 900 |

The browser suites were not run again on this machine: no app code changed. CI: workflow *Room booking app*,
started by hand on commit `769ceb3`, [run 51102433156](https://github.com/altlv/test-automation-room-booker/actions/runs/51102433156),
Ubuntu, Python 3.11: every job passed (337 pytest tests, 220 Chromium tests and scenarios; burn-in runs on pull
requests only).

## Six checks nothing can reach, removed (2026-12-22)

Local Windows 11, Python 3.14.7, Node v24.19.0, Playwright 1.66.1; branch `coverage-gaps`. CI: workflow
*Room booking app*, started by hand on commit `ef320cd`, [run 51073340288](https://github.com/altlv/test-automation-room-booker/actions/runs/51073340288),
Ubuntu, Python 3.11: every job passed (336 pytest tests, 220 Chromium tests and scenarios; burn-in runs on pull
requests only); statement coverage of `booking/` 2 782 of 2 849, branch coverage of `booking/` 845 of 900.
No test was added or changed.

| Check | Command | Before | After |
|---|---|---:|---:|
| pytest | `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json` | 336 passed | 336 passed |
| Statement coverage of `booking/` under pytest (gate 90 %) | `scripts/coverage_report.py --min-statement 90` | 2 788 of 2 857 | 2 778 of 2 845 |
| Branch coverage of `booking/` under pytest, no gate | same | 851 of 912 | 845 of 900 |
| Chromium browser tests and BDD scenarios | `npx playwright test --project e2e --project bdd` | 220 passed | 220 passed |
| Firefox and WebKit | `npx playwright test --project firefox --project webkit` | 354 passed | 354 passed (177 each) |

## E-19, E-20 and E-21 fixed (2026-12-22)

Local Windows 11, Python 3.14.7, Node v24.19.0, Playwright 1.66.1; branch `coverage-gaps`. CI: workflow
*Room booking app*, started by hand on commit `abb3944`, [run 51033345114](https://github.com/altlv/test-automation-room-booker/actions/runs/51033345114),
Ubuntu, Python 3.11: every job passed (336 pytest tests, 220 Chromium tests and scenarios; burn-in runs on pull
requests only); statement coverage of `booking/` 2 792 of 2 861, branch coverage of `booking/` 851 of 912.

| Check | Command | Result |
|---|---|---:|
| pytest | `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json` | 336 passed |
| Statement coverage of `booking/` under pytest (gate 90 %) | `scripts/coverage_report.py --min-statement 90` | 2 788 of 2 857 |
| Branch coverage of `booking/` under pytest, no gate | same | 851 of 912 |
| Function coverage of `booking/`; API operations; documented responses | same, and `scripts/contract_coverage.py` | 350 of 350; 81 of 81; 87 of 87 |
| Chromium browser tests and BDD scenarios | `npx playwright test --project e2e --project bdd` | 220 passed (177 + 43) |
| Firefox and WebKit | `npx playwright test --project firefox --project webkit` | 354 passed (177 each) |

The new tests were also run against the code before the fixes: the 7 pytest cases for E-19 and E-21 failed, and so did
6 of the 12 phone table tests, one for each table without column names. The other 6 tables were already right.

## Requirement triage and accepted coverage gaps (2026-12-22)

Local Windows 11, Python 3.14.7, Node v24.19.0, Playwright 1.66.1; branch `coverage-gaps`. CI: workflow
*Room booking app*, started by hand on commit `989d3fd`, [run 51014587920](https://github.com/altlv/test-automation-room-booker/actions/runs/51014587920),
Ubuntu, Python 3.11: every job passed (330 pytest tests, 208 Chromium tests and scenarios); statement coverage of
`booking/` 2 791 of 2 860, branch coverage of `booking/` 853 of 914, the other measures as below. "Before" is commit 28edbaf, run again on this machine with the same commands.

| Check | Command | Before | After |
|---|---|---:|---:|
| pytest | `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json` | 323 passed | 330 passed |
| Statement coverage of `booking/` under pytest (gate 90 %) | `scripts/coverage_report.py --min-statement 90` | 2 784 of 2 856 | 2 787 of 2 856 |
| Branch coverage of `booking/` under pytest, no gate | same | 849 of 914 | 853 of 914 |
| Function coverage of `booking/` under pytest | same | 350 of 350 | 350 of 350 |
| State and transition coverage, four models | same | 16 of 16, 18 of 18 | 16 of 16, 18 of 18 |
| API operations and documented responses | same, and `scripts/contract_coverage.py` | 81 of 81, 87 of 87 | 81 of 81, 87 of 87 |
| Implemented requirements cited by an automated test or check | same | 126 of 157 | 153 of 157; the other 4 (VIEW-01 to VIEW-04) are checked by hand |
| Chromium browser tests and BDD scenarios | `npx playwright test --project e2e --project bdd` | not run before | 208 passed (165 + 43) |
| The 9 new browser tests in Firefox and WebKit | `npx playwright test phone-layout calendar-views testability --project firefox --project webkit` | first run: 3 failed (E-18 in WebKit; a control without a test ID in both) | 18 passed |
| Published API contract | `scripts/export_openapi.py --check` | up to date | up to date |

The new tests found E-17 (pages wider than a 360 px phone) and E-18 (Enter in the day view, WebKit); both are fixed.
`test_hackathon_verifier_passes` now runs the 10 race batches WS-02 asks for, not 3; on its own the verifier takes about
38 s instead of 24 s.

Each new test was checked by breaking the code it covers, one defect at a time, and restoring it: 9 defects against
the 7 new pytest tests, in throwaway copies, and 9 against the 9 new browser tests. All 18 made a test fail.

## Coverage report: eight named measures (2026-12-22)

Linux, Python 3.13 (CI runs 3.11). `pytest -n auto --cov=booking --cov-report=json:../reports/coverage.json`, then
`scripts/coverage_report.py --min-statement 90`. Branch coverage switched on in `.coveragerc`; status changes recorded
by SQLite triggers in each test database (`tests/state_log.py`).

| Check | Result |
|---|---|
| pytest with the state triggers in every test database, random seeds 7 and the default | 272 passed both times |
| Statement coverage of `booking/` | 2 709 of 2 860 (94.7 %), gate 90 %: PASS |
| Branch coverage of `booking/` | 763 of 914 (83.5 %), no gate |
| Function coverage of `booking/` | 344 of 350 (98.3 %); never entered: the scheduler thread, settings loading from the environment, `purge_expired_sessions` |
| State coverage, four state models | 16 of 16 statuses |
| Transition coverage (0-switch), four state models | 16 of 18: no test cancels a pending booking (pending → cancelled) or leaves the waitlist before an offer (waiting → left) |
| API operation and response coverage | 81 of 81 operations; 87 of 87 documented (operation, status) pairs |
| Requirement citation coverage | 125 of 157 implemented requirements cited by ID in a test file or test name; 32 not cited, VIEW-01 to VIEW-04 among them (checked by hand) |
| Gate check | `--min-statement 99` exits 1; `--min-statement 90` exits 0 |

## API contract tests, random order and parallel pytest (2026-12-21)

Local Windows 11, Python 3.14.7 (CI runs 3.11). CI run 50894916768 on commit `a9064ae` passed every job, with
Python 3.11 on Ubuntu, Windows and macOS. Its macOS browser job was first cancelled because GitHub found no free
macOS runner (no step ran); the re-run passed.

| Check | Result |
|---|---|
| The existing 250 pytest tests with every response validated against the new contract | 246 passed, 4 failed: workshop reservations' `createdAt` was the real local time without a zone (finding E-16). After the fix: 250 passed |
| `tests/test_contract.py` | 22 passed |
| Four defects planted one at a time (`private-booking-leaks-attendees`, `room-capacity-renamed`, `error-loses-request-id`, `workshop-time-without-zone`), whole suite | each caught, each by the contract check; code restored after each. The same four are now `scripts/contract_negative_controls.py` (weekly in CI): 4 of 4 caught on its first run |
| `pytest -n auto` (12 workers) with seeds 1, 2 and 3 | first try: 269 passed, 1 failed (`test_hackathon_verifier_passes`: other workers wrote the contract report into the app folder while the kit verifier checked it does not change). After moving it to `reports/` at the repo root: 270 passed, three times |
| `pytest -n auto --cov=booking` | first try: the same failure, from coverage data files. After `.coveragerc` moved them: 272 passed, statement coverage of `booking/` 94.71 % |
| `scripts/contract_coverage.py` | first run: 79 of 81 operations (`GET /buildings/{id}`, `GET /series/{id}` were never called). After two tests: 81 of 81 |
| Serial run for comparison | about 95 s; parallel about 45 s |

## First CI run on GitHub (2026-12-20, 22:10 UTC)

Commit `4e22009`, the first push of this repository, [run 50686754781](https://github.com/altlv/test-automation-room-booker/actions/runs/50686754781).
8 of 9 jobs passed: app tests on Ubuntu, Windows and macOS (Python 3.11), browser tests and BDD on Ubuntu and macOS,
the dependency audit, the load check and the container build. The browser job on Windows failed one test:
`floors.spec.ts` "changing the building in the form shows that building's floors" read the floor list once, right
after the address changed and before the new building's floors arrived (it got `[]`). A race in the test, not an app
defect. The check now retries until the floors arrive (`expect.poll`). After the fix: the floor tests passed 200
times in a row locally (`--repeat-each 20`), and the test still fails when the floor view is planted to ignore the
chosen building. CI has not run the fix yet.

## Planted defects weekly in CI, doc check on every push (2026-12-21)

Local Windows 11, Node v24.19.0, Python 3.14.7. `negative-controls.mjs` now runs the Chromium projects (e2e, bdd)
only, can be split with `--shard=i/n`, and first runs the suite on the unchanged code.

| Check | Result |
|---|---|
| `--shard=1/4` over 4 named defects | picked 1 (`stamps-in-browser-time`); baseline passed; caught by 2 tests; exit 0 |
| Baseline guard: the date display broken by hand before the run | "BASELINE FAILED: 10 test(s)…", exit 2, no defect reported |
| `scripts/check_docs.py` on the current docs | no problems (12 docs, 44 defects, 165 requirement IDs) |
| `check_docs.py` with six errors planted one at a time (missing file, missing heading, unknown pytest, unknown requirement, unknown defect, wrong defect total) | each reported, exit 1 |

**First CI runs of this change** (commit 5928e2a, 2026-12-21):

- *Planted defects* (run 50806418519, started by hand): all 4 shards passed, so the baseline passed and all 44
  defects were caught on Ubuntu.
- *Room booking app* (run 50806393801) failed on macOS, twice over:
  - App tests were cancelled at the 15-minute limit without ever getting a runner (no runner name, no steps, no
    log): a GitHub capacity problem; no test ran.
  - One browser test failed: floors.spec.ts "keyboard only: Tab reaches a tile…". The trace shows Tab pressed at
    52 329.8 ms and the floor's room data arriving at about 52 333.8 ms, so focus moved on before the tiles existed.
    A flaky test (it had passed on macOS in the four runs before), not an app defect. Fixed by waiting for
    `settled(page)` and the tile before pressing Tab; 30 of 30 repeats passed locally.

## Day-first date fields, VIEW-15 (2026-12-21)

Local Windows 11 Home (10.0.26300), Python 3.14.7, Node v24.19.0, Playwright 1.66.1. Not a fresh clone.
Date fields became plain text in DD/MM/YYYY with typing and paste cleaning (finding E-15).

| Check | Result |
|---|---|
| pytest | 250 passed |
| `npm test` (Chromium e2e + BDD) | 199 passed: 156 browser tests (28 new in `dates.spec.ts`) and 43 BDD scenarios (7 new in `dates.feature`) |
| `npm run test:cross-browser` (Firefox + WebKit) | 312 passed |
| Lint, typecheck | clean |
| Planted defects `date-*` (6) | 6 of 6 caught: month-first display (24 failing tests), month-first reading (37), impossible day accepted (3), first allowed day ignored (3), typed text sent unconverted (72), cleaning switched off (22) |

Writing the cleaning tests found one real problem before commit: the field's `maxlength="10"` cut pasted text before
the cleaning ran, so " 05/01/2027 " became a wrong date. The cap was removed; the cleaning itself stops at 10.

## Playwright 1.66.1 (2026-12-21)

@playwright/test 1.66.0 → 1.66.1 (Dependabot #6). Local Windows 11, Node v24.19.0, browsers reinstalled for 1.66.1.
`npm test` (Chromium e2e + BDD): 164 passed. `npm run test:cross-browser` (Firefox + WebKit): 256 passed.
`npm run lint`: clean. `npm run typecheck`: PASS.

## ESLint 10 (2026-12-21)

ESLint 9.39.5 → 10.17.0 and @eslint/js 9.39.5 → 10.0.1 (Dependabot #7, #8). Local Windows 11, Node v24.19.0.
`npm run lint`: clean, no peer-dependency conflicts (typescript-eslint 8.76.0 and eslint-plugin-playwright 2.12.3
both accept ESLint 10). A probe file with a `test.only`, a `waitForTimeout` and a one-shot page read got all three
errors, so the rules still run. `npm run typecheck`: PASS.

## Open issues fixed, Firefox and WebKit added (2026-12-21)

Local Windows 11 Home (10.0.26300), Python 3.14.7, Node v24.19.0, Playwright 1.66.0 (Chromium, Firefox 162.0,
WebKit 27.2). Not a fresh clone. CI has not run these changes yet.

| Check | Result |
|---|---|
| `pytest --cov=booking` | PASS: 250 passed (4 new for SUP-10), statement coverage of `booking/` 94 % |
| `npm run typecheck`, `npm run lint` | PASS |
| `npm test` (Chromium) | PASS: 164 passed (128 browser, 36 BDD) |
| `npm run test:cross-browser` (first run, before the fixes below) | FAIL: 248 passed, 6 failed. 4 in WebKit were E-13, a real defect: clicks on the 3D floor view landed on the wrong room. 2 were the clickjacking test, which only knew Chromium's error page |
| `npm run test:cross-browser` (after the fixes) | PASS: 256 passed (128 in Firefox, 128 in WebKit) |
| Clickjacking check with the framing headers planted out, in Firefox and WebKit | FAIL as it should: caught in both |
| Planted defects for this change, plus the floor-view ones (CSS changed) | 7 of 7 caught: `invites-ignore-ticks` (10 tests), `booked-message-shows-id` (3), `support-reply-without-version` (3), `support-ignores-version` (3), `booked-shown-as-closed` (7), `busy-tile-opens-dialog` (3), `reduced-motion-keeps-3d` (3) |
| `npm run diagrams`, `npm run tour-screenshots` | PASS: 13 diagrams, 10 screenshots (the floor view looks different now) |
| Dependabot updates | Taken: Playwright 1.66.0, axe-core 4.14.1, @types/node 26.6.12, setup-python 7.1.0. Declined: TypeScript 7.1.2, whose compiler crashed on this project and which typescript-eslint does not support yet |

## Test practice fixes after the first CI run (2026-12-21)

Same machine and versions as the 2026-12-21 run below. Not a fresh clone. CI has not run these changes yet.

| Change | Check | Result |
|---|---|---|
| ESLint with `eslint-plugin-playwright` and a rule against one-shot page reads (`npm run lint`) | Lint over all specs and steps | PASS after fixes: two `networkidle` waits, two `count()` reads, one unused variable, and four "absence" checks that now settle the page first and say why they read once |
| | The original failing line put back | Lint flags it (`no-restricted-syntax`) |
| `<html data-pending-requests>` (TEST-10) and `settled(page)` replace `networkidle` | `tests/testability.spec.ts` (2 tests) | PASS; planted `pending-never-counted` and `pending-stuck-after-error` are both caught |
| Page reads guarded only by a count now use `expect.poll` (floors, removed filter, support inbox) | Burn-in: the 7 changed spec files, `--repeat-each 10` | PASS: 1 030 passed, 0 failed (9.0 min) |
| Everything | `pytest`; `npm test` | PASS: 246 passed; 160 passed (124 browser, 36 BDD) |
| CI burn-in job for pull requests | Workflow parses (js-yaml); the changed-spec command tried locally | Not run on GitHub yet (it runs only on pull requests) |

The runs below were made before this project became a standalone repository, in the fork
`altlv/atd-2026-completion-theater-hackathon` on branch `feature/room-booking`; commit IDs in them refer to that
fork. The first run in this repository is at the end of the "Latest" section.

This repository is published as one squashed commit, replaced whenever the history is folded again. Commit IDs named
in the runs below (including `4e22009`, the first push) belong to earlier history and may no longer exist on GitHub;
the files they describe are the ones published.

## Latest: tour and testing guide added (2026-12-21)

In this repository's working copy, before committing the tour, the testing guide and SECURITY.md. Local Windows 11
Home (10.0.26300), Python 3.14.7 (new `.venv` from `requirements-dev.txt`), Node v24.19.0, Playwright 1.63.0
(Chromium). Not a fresh clone.

| Step | Result |
|---|---|
| `python -m pytest --cov=booking` | PASS: 246 passed (8 new in `tests/test_tour.py`), statement coverage of `booking/` 94 % |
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
| `python -m pytest --cov=booking` (CI threshold 90 %) | PASS: 238 passed, statement coverage of `booking/` 94 % |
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
| `pytest --cov=booking` | PASS: 238 passed, statement coverage of `booking/` 94 % |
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
