# test-automation-room-booker

A test automation demo. The app under test is a realistic meeting-room booking product, built to practise and
demonstrate test automation against: UI, API,
contract, BDD, accessibility, security, time-dependent and exploratory testing. Three buildings in three time zones,
four roles plus permissions for one person, approvals, check-in and no-shows, recurring bookings, a waitlist, closures, reports, an audit log, help
and support messages, and agent tools (WebMCP). All data is fictional and nothing ever leaves the app.

> **Origin.** This project was built on top of the challenge of the
> [Completion Theater Hackathon](https://agiletestingdays.com/2026/session/completion-theater-hackathon-build-it-prove-it-smash-it/)
> at Agile Testing Days 2026, by Dragan Spiridonov. It started from the hackathon's Session Seat Desk starter and
> still implements that API ([docs/01-Starter-PRD.md](docs/01-Starter-PRD.md)), so the hackathon's verifier
> ([tools/verify.py](tools/verify.py)) passes against it. The hackathon kit's MIT licence and copyright are kept in
> [LICENSE](LICENSE).

![The system in context](room-booking/docs/architecture/01-context.svg)

## Quick start

**Without installing anything:** [open it in GitHub Codespaces](https://codespaces.new/altlv/test-automation-room-booker).
It installs everything, starts the app with the tour's demo data and opens it in a browser tab. It needs a GitHub account
and uses that account's Codespaces allowance. Leave port 8765 private, as it is by default: see [SECURITY.md](SECURITY.md).

**On your machine:**

```sh
git clone https://github.com/altlv/test-automation-room-booker.git
cd test-automation-room-booker
```

Python 3.11 or newer. Keep the virtual environment at the repository root, **outside** `room-booking/` (the
hackathon verifier refuses an interpreter inside the app folder).

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\pip install -r room-booking\requirements-dev.txt
cd room-booking
..\.venv\Scripts\python run.py --reset --profile demo
..\.venv\Scripts\python run.py
```

macOS and Linux:

```sh
python3 -m venv .venv
.venv/bin/pip install -r room-booking/requirements-dev.txt
cd room-booking
../.venv/bin/python run.py --reset --profile demo
../.venv/bin/python run.py
```

Open http://127.0.0.1:8765 and sign in as `ada` (employee), `bo` (employee), `cy` (assistant), `fran` (facility
admin) or `aud` (auditor). The password is the username followed by `-demo-pass`, for example `ada-demo-pass`. These
are fixture accounts, never real ones. API documentation: http://127.0.0.1:8765/docs. The same contract, with a schema for
every response, is published as [room-booking/docs/openapi.json](room-booking/docs/openapi.json).

## Run the tests

```sh
cd room-booking
../.venv/bin/python -m pytest -n auto         # 1060 API, contract, rule, security, process, tour and tooling tests, in parallel   (Windows: ..\.venv\Scripts\python)
cd e2e
npm ci && npx playwright install chromium     # once
npm test                                      # 429 browser tests and 96 BDD scenarios, in Chromium
npx playwright install firefox webkit && npm run test:cross-browser   # the 414 browser tests in Firefox and WebKit
node scripts/negative-controls.mjs            # audit, on demand: plants 44 defects one at a time and checks the tests catch each
```

Every test gets its own database and a frozen clock (Monday 4 January 2027, 08:00), so the tests share nothing and
can run in any order.

## Where to go next

| You want to… | Read |
| --- | --- |
| Click through the product as each role, in 20–30 minutes | [room-booking/TOUR.md](room-booking/TOUR.md) |
| Practise: thirteen exercises with solutions, by hand, API, browser and BDD | [room-booking/EXERCISES.md](room-booking/EXERCISES.md) |
| Write your own automated tests against it | [room-booking/TESTING-GUIDE.md](room-booking/TESTING-GUIDE.md) |
| See what the product does, every setting and the test hooks | [room-booking/README.md](room-booking/README.md) |
| Understand how it is built (UML diagrams) | [room-booking/ARCHITECTURE.md](room-booking/ARCHITECTURE.md) |
| Know every rule, with acceptance criteria and OWASP mapping | [room-booking/REQUIREMENTS.md](room-booking/REQUIREMENTS.md) |
| See which test layer covers which risk, and what is not tested | [room-booking/TEST-STRATEGY.md](room-booking/TEST-STRATEGY.md) |
| Read the findings of hands-on exploratory sessions | [room-booking/EXPLORATORY.md](room-booking/EXPLORATORY.md) |
| Think a feature through before building it: what it needs, and what it sets off | [room-booking/FEATURE-MAP.md](room-booking/FEATURE-MAP.md) |
| See what the product owner asked for, and what is still open | [room-booking/FEEDBACK.md](room-booking/FEEDBACK.md) |
| See the current test results, and the failures behind them | [room-booking/e2e/RESULTS.md](room-booking/e2e/RESULTS.md) |
| Know what is safe to do with it, and how to report a problem | [SECURITY.md](SECURITY.md) |

## Repository structure

| Folder / file | Purpose |
| --- | --- |
| `room-booking/` | The app, its tests and its documentation: see the next table |
| `docs/` | The hackathon's starter requirements and API contract, which the app still implements |
| `tools/` | The hackathon's verifier, see [tools/README.md](tools/README.md) |
| `.github/` | CI on Ubuntu and Windows: checks on every push, a nightly run (macOS only on demand), the planted-defect audit on demand; Dependabot |
| `.devcontainer/` | The one-click start in GitHub Codespaces |
| `SECURITY.md` | What is safe to do with this demo, and how to report a problem |
| `LICENSE` | MIT |
| `README.md` | This page |

Inside `room-booking/`:

| Folder / file | Purpose |
| --- | --- |
| **The app** | |
| `room-booking/booking/` | The server, in Python (FastAPI): one file per subject, such as `rooms.py`, `bookings.py`, `waitlist.py` |
| `room-booking/static/` | The pages: HTML, CSS and JavaScript without a build step; `static/i18n/` holds the English and German texts |
| `room-booking/seed.json` | The demo data: buildings, floors, rooms, people |
| `room-booking/run.py` | Starts the app, or resets its data |
| `room-booking/Dockerfile` | The app as a container |
| `room-booking/requirements.txt` | What the app needs to run |
| **The tests** | |
| `room-booking/tests/` | API, rule, contract and security tests (pytest); shared fixtures in `tests/conftest.py` |
| `room-booking/e2e/` | Browser tests (Playwright, TypeScript) and BDD scenarios, laid out below |
| `room-booking/scripts/` | Checks and audits: documentation, API contract, coverage, security scan, load, random-bug measurement, vetting |
| `room-booking/pytest.ini` | pytest settings |
| `room-booking/requirements-dev.txt` | What the tests need |
| `room-booking/adapter.json` | How the hackathon's verifier starts the app |
| **The documentation** | |
| `room-booking/README.md` | What the product does, every setting and test hook |
| `room-booking/REQUIREMENTS.md` | Every rule, numbered, with acceptance criteria |
| `room-booking/FEATURE-MAP.md` | What must be true for a feature to work, and what happens down the chain |
| `room-booking/VETTING.md` | The checklist and the three reviewers a change has to pass before anyone relies on it, with the records |
| `room-booking/FEEDBACK.md` | What the product owner asked for, and what proves it is done |
| `room-booking/ARCHITECTURE.md` | How it is built, in UML diagrams |
| `room-booking/TEST-STRATEGY.md` | Which layer covers which risk, and what is not tested |
| `room-booking/TESTING-GUIDE.md` | How to write your own tests against the app |
| `room-booking/EXERCISES.md` | Exercises to practise on |
| `room-booking/SOLUTIONS.md` | Their solutions |
| `room-booking/TOUR.md` | A guided tour of the product, by role |
| `room-booking/EXPLORATORY.md` | Findings of hands-on sessions |
| `room-booking/docs/` | The published API contract, diagrams and tour pictures |

Inside `room-booking/e2e/`, the Playwright project:

| Folder / file | Purpose |
| --- | --- |
| [`tests/`](room-booking/e2e/tests) | Browser tests, one file per subject |
| [`features/`](room-booking/e2e/features) | BDD scenarios in plain language (Gherkin) |
| [`steps/`](room-booking/e2e/steps) | The code behind the scenarios |
| [`support/`](room-booking/e2e/support) | Fixtures: an app of its own per test, sign-in, an API client |
| [`scripts/`](room-booking/e2e/scripts) | Audits on demand, tour pictures, diagrams |
| [`playwright.config.ts`](room-booking/e2e/playwright.config.ts) | Browsers, reports, no retries |
| [`RESULTS.md`](room-booking/e2e/RESULTS.md) | Current results and recorded test runs, good and bad; older ones in [`RESULTS-ARCHIVE.md`](room-booking/e2e/RESULTS-ARCHIVE.md) |
| reports/ | Reports, traces and screenshots of failed tests; created by a run, not in the repository |

**Principles**

- Every test gets its own app and database, so tests share nothing and run in any order.
- Expected results come from the written requirement, and the test names it.
- After an action on a page, the test asks the server whether it really happened.
- A new test is seen to fail on broken code before it counts.
- No retries: a test that passes only sometimes is a defect.
- Elements are found by role, label or `data-testid`, never by styling. There are no page-object classes: shared steps are
  fixtures and small functions next to the tests that use them.

## Status

A demo, not a product: one process per database, demo passwords, a test API that can freeze the clock (only on
loopback). Do not expose it to the internet; see [SECURITY.md](SECURITY.md). CI runs on every push (the first run passed 8 of 9 jobs; see the results file for the one test that failed and its
fix); the recorded runs are in
[room-booking/e2e/RESULTS.md](room-booking/e2e/RESULTS.md).

## Licence and credits

MIT, see [LICENSE](LICENSE): copyright (c) 2026 Dragan Spiridonov and contributors. Built on the Agile Testing Days 2026
Completion Theater Hackathon challenge and starter kit.
