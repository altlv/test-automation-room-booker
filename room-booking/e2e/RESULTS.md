# Test results

What was run, when, where, and what came out, failures included. Only recorded runs: something that has not run says so.
Older entries are in [RESULTS-ARCHIVE.md](RESULTS-ARCHIVE.md), word for word. What is tested and why is in
[TEST-STRATEGY.md](../TEST-STRATEGY.md); faults found by hand are in [EXPLORATORY.md](../EXPLORATORY.md).

## Current state

As of 2026-12-28, version `9728927` (three dependency updates). The one commit after it that touches more than this page,
`1e10236`, changes documents, a comment and the doc check; the main checks passed on it too. No test failed.

| Check | Where | Result |
|---|---|---|
| pytest | CI, Ubuntu and Windows (Python 3.11), Ubuntu (Python 3.14) | 948 passed in each |
| Browser tests and BDD, Chromium | CI, Ubuntu and Windows | 430 passed in each |
| Browser tests, Firefox and WebKit | CI, Ubuntu | 682 passed |
| Docs, API contract file, lint, types | CI, Ubuntu | passed |
| OWASP ZAP scan, load check, dependency audit, container, dev container | CI, Ubuntu | passed |
| Burn-in of changed specs | CI | skipped: it runs on pull requests only |

Runs: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52287467063), [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52287462545), [main checks on `1e10236`](https://github.com/altlv/test-automation-room-booker/actions/runs/52288619276).

Not part of every run, so their last result belongs to an older version:

| Check | Last run | Result |
|---|---|---|
| Random bugs, server | 2026-12-28, `4d6e10f` | 209 of 240 noticed ([details](#2026-12-28-a-third-random-sample-seed-3)) |
| Random bugs, pages | 2026-12-28, `65e885b` | 43 of 60 noticed (same place) |
| Planted-defect audit | 2026-12-23, `db6fe53`: [run](https://github.com/altlv/test-automation-room-booker/actions/runs/51337017329) | all 44 defects and all 4 contract defects caught |
| macOS, by hand | 2026-12-27, `e528cf6`: [Apple silicon](https://github.com/altlv/test-automation-room-booker/actions/runs/52156848042), [Intel](https://github.com/altlv/test-automation-room-booker/actions/runs/52156851317) | 667 pytest, 320 browser and BDD passed on each |

What is not tested at all is listed in [TEST-STRATEGY.md](../TEST-STRATEGY.md#not-tested).

Known and open: pytest takes about 10 minutes on Windows in CI (9:31 in this run) and under 3 on Ubuntu. The cause has not
been looked into.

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

## Defects the suite found in the app

| Date | Defect | Found by | Fix |
|---|---|---|---|
| 2026-12-20 | WCAG 2.5.3 Label in Name: a floor tile's accessible name ("Ember, 20 seats, Free") did not contain its visible text ("Ember 20"), so voice-control users could miss it | axe, `a11y.spec.ts` | The label now starts with the visible text: "Ember 20 seats, Free" |
| 2026-12-20 | WCAG 2.5.8 Target Size: the notification checkboxes in Settings were smaller than 24 px with too little space around them | axe, `a11y.spec.ts` | Checkboxes are 24 px |
| 2026-12-20 | With `prefers-reduced-motion: reduce`, the floor view kept its 3D transform; VIEW-08 requires the flat layout. The earlier hand check missed it | floors › reduced motion and small screens get the flat layout | `static/styles.css`: reduced motion now gets the same flat rules as small screens |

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
