# test-automation-room-booker

A test automation demo. The app under test is a realistic meeting-room booking product, built to practise and
demonstrate test automation against: UI, API,
contract, BDD, accessibility, security, time-dependent and exploratory testing. Three buildings in three time zones,
five roles, approvals, check-in and no-shows, recurring bookings, a waitlist, closures, reports, an audit log, help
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
../.venv/bin/python -m pytest -n auto         # 383 API, contract, rule, security, process, tour and tooling tests, in parallel   (Windows: ..\.venv\Scripts\python)
cd e2e
npm ci && npx playwright install chromium     # once
npm test                                      # 183 browser tests and 45 BDD scenarios, in Chromium
npx playwright install firefox webkit && npm run test:cross-browser   # the 183 browser tests in Firefox and WebKit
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
| See recorded test runs and planted-bug results | [room-booking/e2e/RESULTS.md](room-booking/e2e/RESULTS.md) |
| Know what is safe to do with it, and how to report a problem | [SECURITY.md](SECURITY.md) |

## Repository layout

```
room-booking/          the app (booking/, static/), its tests (tests/, e2e/) and its documentation
tools/                 the hackathon verifier (verify.py, snapshot.py, adapter.example.json), see tools/README.md
docs/                  the hackathon's starter PRD and API contract the app still implements
.devcontainer/         the one-click start for GitHub Codespaces
.github/               CI on Ubuntu, Windows and macOS; Dependabot
```

## Status

A demo, not a product: one process per database, demo passwords, a test API that can freeze the clock (only on
loopback). Do not expose it to the internet; see [SECURITY.md](SECURITY.md). CI runs on every push (the first run passed 8 of 9 jobs; see the results file for the one test that failed and its
fix); the recorded runs are in
[room-booking/e2e/RESULTS.md](room-booking/e2e/RESULTS.md).

## Licence and credits

MIT, see [LICENSE](LICENSE): copyright (c) 2026 Dragan Spiridonov and contributors. Built on the Agile Testing Days 2026
Completion Theater Hackathon challenge and starter kit.
