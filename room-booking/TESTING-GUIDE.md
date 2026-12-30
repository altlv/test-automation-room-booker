# Testing guide

How to write your own automated checks against the Room Booking app, and how the suites in this repository do it.
For *what* is tested and why, see [TEST-STRATEGY.md](TEST-STRATEGY.md); for a click-through of the product, see
[TOUR.md](TOUR.md). The code samples below are copied from tests that pass.

## 1. The ground rules

Every suite here follows the same four rules. Keep them and your tests will be fast, parallel and stable.

1. **Each test gets its own app and its own data.** A pytest test gets a fresh SQLite database in `tmp_path`. A
   browser test starts its own `run.py` process on a free port with its own `DATA_DIR`. Nothing is shared, so tests
   run in any order and in parallel.
2. **The clock is frozen.** Tests never depend on the real date. The suites start at **Monday 4 January 2027,
   08:00** office time (Europe/Berlin) and move time on purpose, through the test API. No test sleeps to wait for
   time to pass.
3. **Set up through the API, as a real user.** Test data goes in through the same endpoints and rules a person uses
   (with a seeded user's token), never by writing to the database. Then the rules can't be skipped by accident.
4. **Check the result from a second side.** A UI check also reads the server's answer through a separate API client;
   an API check also reads the stored rows where it matters. A test that only looks at what it just did can't tell a
   real write from a page that merely shows one.

Retries are switched off (`retries: 0`), and `test.only` fails the run (`forbidOnly`). A failure is a finding: open
its trace and find out why. There is no quarantine list in this repository. `npm run lint` (in `e2e/`) enforces the
waiting rules of section 6.

## 2. Test hooks the app gives you

| Hook | How | What for |
| --- | --- | --- |
| Frozen clock | `APP_NOW=2027-01-04T08:00` when starting | Repeatable "today", "past" and opening hours |
| Test API | `ENABLE_TEST_API=1` (refused unless the host is loopback) | Adds the endpoints below under `/api/v1/test/`, and turns off rate limiting |
| Sign in without a password | `POST /test/session {"username": "ada"}` | Sets the session cookie; returns a CSRF token and an API token |
| Move the clock | `POST /test/clock {"now": "2027-01-05T09:50"}` or `{"advanceMinutes": 30}` | Check-in windows, no-shows, reminders, approval timeouts |
| Run a scheduled job now | `POST /test/jobs/{name}/run` | `release-no-shows`, `reject-stale-pending`, `send-reminders`, `expire-waitlist-offers`, `anonymize-old-data`, `purge-sessions` |
| Read notifications | `GET /test/outbox?recipient=ada`, empty it with `DELETE /test/outbox` | Check what people were told, without an email server |
| Reset the data | `run.py --reset --profile NAME`, or `POST /test/reset?profile=NAME` | Start from a known state |
| Sequential IDs | `DETERMINISTIC_IDS=1` | `BK-000001`, `BK-000002`, … for snapshot comparisons |
| No background jobs | `RUN_SCHEDULER=0` | Jobs run only when a test asks |
| Request IDs | Every error body has `requestId`, also sent as the `X-Request-Id` header | Put it in failure messages; it matches the server log line |
| Requests in flight | `<html data-pending-requests="N">`, and `settled(page)` in `e2e/support/fixtures.ts` waits for `0` | Know the page has finished loading, without `networkidle` or a sleep |

The test API exists only for testing. Never turn it on where real people use the app (see
[SECURITY.md](../SECURITY.md)).

## 3. Test data

**Seeded people and rooms** are fixed and fictional. Passwords are `<username>-demo-pass`.

| User | Role | Notes |
| --- | --- | --- |
| `ada`, `bo` | employee | Book for themselves |
| `cy` | assistant | Books for `ada`; may book the Aurora boardroom |
| `fran` | facility admin | Everything |
| `aud` | auditor | Reads everything, changes nothing |

Rooms worth knowing for boundary tests: **Dune** seats 2 and doesn't use check-in, **Atlas** 4, **Boreal** 8,
**Cedar** 12, **Ember** 20 with a 15-minute cleaning buffer, **Aurora boardroom** (North Office, Helsinki) needs
approval and only assistants and admins may book it, **Kiln** (West Lab, London) allows 2 hours at most. The full
list is in [seed.json](seed.json).

**Profiles** give a starting state: `empty` (the default: no bookings), `demo` (sample bookings on the next
weekday, two support requests), `busy-week` (about 80 % of slots taken next week) and `edge-cases` (bookings on
every boundary). Most tests start from `empty` and build exactly what they need, so the setup is readable in the
test itself.

**Unique values.** Requests that create something carry a `requestKey`. Sending the same key with the same content
returns the first result instead of creating a second; the same key with different content gets
409 `IDEMPOTENCY_KEY_REUSED`. Give each setup call its own key, and reuse a key only when testing retries.

**Nothing is deleted.** Cancelled, released and rejected bookings and closed support requests stay in the
database with their status. Lists hide them by default (`status=pending,active,checked_in`); ask for them with a
status filter or "Show removed". Assert on status, not on absence.

**Watch the per-person limits** when a test books a lot for one user: at most 10 upcoming bookings and 14½ hours
(one whole day) a day. Spread setup across users, or the rules will refuse your setup.

## 4. Finding elements on the page

Use, in this order:

1. **Roles and labels**: `page.getByRole('button', { name: 'Book' })`, `page.getByLabel('Number of people')`.
   Every input has a real label, so these work and they also check accessibility.
2. **`data-testid`** for things without a stable name: rows, results, messages, dialogs. Names are kebab-case and
   read as *what it is*: `room-row`, `book-room`, `book-dialog`, `book-dialog-error`, `booking-row`, `toast`,
   `all-show-removed`, `floor-room`. Rows also carry their data: `data-room-id`, `data-booking-id`, `data-version`,
   `data-status`.
3. **Never** CSS classes, element positions or visible text that may be translated (the UI is also in German).

Pages are deep-linkable, so tests can open the page they need directly: `#/find`, `#/bookings?view=past`,
`#/all?removed=shown`, `#/floors?buildingId=B-HQ&date=2027-01-04&start=09:00&end=10:00`, `#/admin?section=users`,
`#/help?id=SR-DEMO1`. The route list is in [ARCHITECTURE.md](ARCHITECTURE.md#4-page-components).

**Dates have two forms (VIEW-15).** Date fields on the page show and take `DD/MM/YYYY`, whatever the browser's
language, so fill them with `fill('05/01/2027')` and expect `toHaveValue('05/01/2027')`. Everything machine-facing
uses ISO `YYYY-MM-DD`: the API, page addresses (`#/schedule?date=2027-01-05`), the test hooks and the WebMCP tools.
A test that types ISO into a date field gets the page's format error, which `dates.spec.ts` checks on purpose.

## 5. One example per layer

### API test (pytest)

`tests/conftest.py` gives you a `client` (FastAPI's TestClient on a fresh database), one fixture per seeded user
(`ada`, `bo`, `cy`, `fran`, `aud`, each an API client with that user's token), and helpers such as `assert_error`,
`set_clock`, `run_job` and `outbox`. From [tests/test_tour.py](tests/test_tour.py):

```python
def test_stop8_clock_check_in_and_no_shows(client, ada, as_user):
    set_clock(client, '2027-01-05T09:25')
    pairing = mine(ada, 'Pairing: flaky suite')
    assert pairing['checkInOpen'] is True
    assert ada.post(f"/bookings/{pairing['id']}/check-in").status_code == 200
    set_clock(client, '2027-01-05T09:50')
    assert len(run_job(client, 'release-no-shows')) == 2
```

Name tests after the requirement they prove (`test_br04_…`, `test_sup06_…`), so a failure points at a rule.

### API test checking the store too

The response can say one thing and the database another. Where that matters (idempotency, soft delete, audit),
read the rows. From [tests/test_support.py](tests/test_support.py):

```python
def test_sup01_the_same_request_key_returns_the_first_request_and_different_content_conflicts(ada, bo, settings):
    first = ask(ada).json()
    replay = ask(ada)
    assert replay.status_code == 200 and replay.json()['id'] == first['id']
    assert_error(ask(ada, subject='Something else'), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert_error(ask(bo), 409, 'IDEMPOTENCY_KEY_REUSED')                          # another person's key
    assert len(rows(settings, 'support_requests')) == 1 and len(rows(settings, 'support_messages')) == 1
```

### The API contract (checked for you)

You don't call the contract check: a hook in `tests/conftest.py` attaches it to every `TestClient`, so every response
your pytest test gets is validated against `docs/openapi.json` (the response schemas live in `booking/contract.py`).
The test fails, with the path to the wrong field, if a response has a field the schema doesn't list, lacks one, has
the wrong type or format, uses an undocumented status, or is an error without the Error body. When you change what
an endpoint returns, change its schema in `booking/contract.py` and run `python scripts/export_openapi.py`;
`test_api11_published_spec_matches_the_app` fails until the published file matches. The schemas are strict on
purpose: someone else's private booking is the same object without `title`, `attendees`, `requestKey` and
`cancelNote`, and the schema says those four come together or not at all, so a partial leak fails.

### Browser test (Playwright)

`e2e/support/fixtures.ts` gives every test its own app (`app`), a way to act as a seeded user through the API
(`as('ada')`), and `signIn('fran', '#/all')`, which signs in through the test API and opens a page. From
[e2e/tests/removed-filter.spec.ts](e2e/tests/removed-filter.spec.ts), where `everyStatus` first makes one booking
in each status through the real API:

```ts
test('hidden by default: only live bookings are listed, the count of hidden ones is shown, and the server was asked for live statuses', async ({ page, signIn, as }) => {
  const data = await everyStatus(as);
  const listCall = page.waitForRequest((r) => r.url().includes('/api/v1/bookings?') && !r.url().includes('limit=1'));
  await signIn('fran', '#/all');
  const url = new URL((await listCall).url());
  expect(url.searchParams.get('status')).toBe('pending,active,checked_in');
  await expect(rows(page)).toHaveCount(2);
  expect(await ids(page)).toEqual(data.live);
  await expect(page.getByTestId('all-hidden-removed')).toHaveText('3 removed bookings are hidden. Tick "Show removed" to see them.');
  await expect(page.getByTestId('all-show-removed')).not.toBeChecked();
});
```

Three sides agree here: what the page shows, the request it sent, and the data made through the API.

### BDD scenario (playwright-bdd)

Gherkin is for acceptance: rules a product owner would read and sign off, in their words. Edge cases go in pytest
and the browser tests. From [e2e/features/booking.feature](e2e/features/booking.feature):

```gherkin
Scenario: A room is not booked for more people than it seats
  When Ada books "Atlas" today from 09:00 to 10:00 for 5 people as "Too many"
  Then the booking is refused because the room is too small
  And Ada has no bookings
```

The steps live in [e2e/steps/room-booking.steps.ts](e2e/steps/room-booking.steps.ts) and use the same fixtures:

```ts
Then('the booking is refused because the room is too small', ({ world }) => {
  expect(world.last!.body.error?.code).toBe('CAPACITY_EXCEEDED');
});
```

Reuse an existing step before writing a new one, and keep people and rooms named as the business names them
("Ada", "Cedar"), never by ID.

## 6. Time, waiting and flakiness

- **Wait for a state, never for a time.** Use web-first assertions (`await expect(locator).toHaveText(…)`), which
  retry until they pass or time out. When there is no matcher for what you read (a list of `data-*` values, say),
  wrap the read in `expect.poll(() => …)` so it retries too.
- **Never read the page once and assert on the result.** `expect(await locator.evaluateAll(…)).toEqual(…)` reads
  whatever is on the page at that instant. That is how the first CI run failed: on Windows, a floor-view test read
  the floor list right after the address changed and got `[]`, because the new building's floors hadn't arrived
  (see [e2e/RESULTS-ARCHIVE.md](e2e/RESULTS-ARCHIVE.md)). It passed on every other machine.
- **Checks that something did *not* happen** (an injected script didn't run, a draft is gone) are the exception: a
  retrying check would pass at once and prove nothing. Wait for the page to settle (`await settled(page)`), then
  read once, with a comment that says so.
- **Lint enforces this.** `npm run lint` runs ESLint with `eslint-plugin-playwright` (no `waitForTimeout`, no
  `networkidle`, no missing `await`, no `test.only` or skipped tests, web-first assertions) plus a rule of our own
  against one-shot reads like the one above, which the plugin's rule does not recognise. CI runs it before the
  tests.
- **Wait for the answer you mean.** A page may show a first result and then the one you asked for. The tour
  screenshot script hit this: the Find page showed today's rooms before Tuesday's search came back. Assert on
  something only the right answer has (see `e2e/scripts/tour-screenshots.mjs`).
- **Time zones.** The API reports instants in UTC and booking times in the building's local time. Harbour HQ is
  Berlin, North Office Helsinki (one hour ahead), West Lab London (one hour behind). A browser test can set
  `timezoneId` to prove the page shows office time, not the browser's.
- **Moving the clock forward ends sessions** that have been idle 8 hours in app time. After a big jump, sign in
  again or use API tokens.
- **The scheduler.** The browser tests run with it on (every 30 s), the pytest suite with it off. A test that
  depends on a job should run it itself through the test API instead of waiting for it.
- **Burn in new and changed tests.** Before trusting a test, run it many times: `npx playwright test
  tests/floors.spec.ts --repeat-each 20`. In a pull request, CI does this for you: every changed spec runs 10 times
  on Linux.

## 7. Proving a test can fail

A test that never fails proves nothing. `e2e/scripts/negative-controls.mjs` plants one defect at a time in the app
(a one-line change to a real file), runs the Chromium browser tests and BDD scenarios, records which tests failed,
and restores the file, also when the run is interrupted. A defect that no test catches is a gap; each gap found so
far got a new test (see [e2e/RESULTS-ARCHIVE.md](e2e/RESULTS-ARCHIVE.md)).

Before any defect, it runs the suite on the unchanged code: if anything fails there, a "caught" would mean nothing,
so it stops with exit 2. It exits 1 when a defect gets through.

```sh
cd room-booking/e2e
node scripts/negative-controls.mjs                  # all defects, about 2 minutes each
node scripts/negative-controls.mjs framing-allowed   # one defect by id
node scripts/negative-controls.mjs --shard=2/4       # every 4th defect, starting with the 2nd (how CI splits them)
```

**This is an audit of the tests, run on demand.** Normal CI never plants anything. When you want to know whether the
tests would notice a bug (after a large change to the tests, or before relying on them), run the script, or start the
workflow *Planted defects (audit, on demand)* (`.github/workflows/negative-controls.yml`) from the Actions tab. It
works in a throwaway checkout, split over 4 parallel jobs, commits nothing and uploads its JSON results.

**The docs are checked too.** `python room-booking/scripts/check_docs.py` fails when a doc links to a missing file
or heading, names a test or spec that does not exist, cites an undefined requirement ID, or states a planted-defect
total that does not match the script. It runs on every push.

To add a defect, add an entry to `DEFECTS` in `e2e/scripts/defects.mjs`: the file, the exact text to find (`from`, which must occur once), what
to replace it with (`to`) and a sentence saying what breaks (`what`). Don't edit app files while it runs.

The defects above are chosen by hand, so they show that known risks are covered, not how good the tests are overall.
For that, two scripts pick small bugs **at random** and report the share the tests notice, with a 95 % interval. They
work on temporary copies and are also started by hand only. Use a new `--seed` after adding tests: the old seed would
only show that you wrote tests for that list.

```sh
cd room-booking
python scripts/mutation_test.py --sample 240 --seed 6        # booking/, with pytest: about 20 minutes on 12 cores
cd e2e && node scripts/mutation-test.mjs --sample=60 --seed=6   # static/js, with the browser and BDD tests: up to 2 hours
```

A bug no test notices is either a gap or a change that makes no difference; that takes a person to judge.

The API contract has its own, pytest-side script: `python scripts/contract_negative_controls.py` plants four response
defects (a private booking's attendees leaking, a renamed room field, errors without the request ID, a timestamp
without its zone) and expects each to fail through the contract check, not by luck elsewhere. It is part of the
same on-demand workflow. For any other pytest test, do the same by hand: break the line, run the test you expect to fail, and
put the line back.

## 8. Running and reading results

| Command (from `room-booking/`) | What runs |
| --- | --- |
| `../.venv/bin/python -m pytest` | API, rules, security, process and tour checks (Windows: `..\.venv\Scripts\python`) |
| `../.venv/bin/python -m pytest -k sup` | Only tests whose names contain `sup` |
| `../.venv/bin/python -m pytest --cov=booking --cov-report=json:../reports/coverage.json` then `../.venv/bin/python scripts/coverage_report.py` | With coverage, then the coverage report: eight named measures (see TEST-STRATEGY.md, Coverage measures). CI fails when statement coverage of `booking/` is below 90 % |
| `../.venv/bin/python -m pytest -n auto` | On every CPU core (pytest-xdist), as CI does |
| `../.venv/bin/python -m pytest -p randomly --randomly-seed=1234` | Repeat one random order: the seed is printed at the top of every run |
| `../.venv/bin/python -m pytest -p no:randomly` | In file order, for debugging |
| `../.venv/bin/python scripts/contract_coverage.py` | After pytest: which documented API operations the run exercised (fails if one never succeeded) |
| `../.venv/bin/python scripts/export_openapi.py` | Rewrite `docs/openapi.json` after changing a route or a response schema |
| `cd e2e && npm test` | Browser tests and BDD scenarios |
| `cd e2e && npm run test:e2e` / `npm run test:bdd` | One of the two |
| `cd e2e && npm run test:cross-browser` | The browser tests in Firefox and WebKit (`npx playwright install firefox webkit` once) |
| `cd e2e && npx playwright test tests/support.spec.ts --headed` | One file, with a visible browser |
| `cd e2e && npm run lint` | ESLint with the Playwright rules |
| `cd e2e && npx playwright test tests/floors.spec.ts --repeat-each 20` | One file, 20 times: burn in a new or changed test |
| `cd e2e && npm run report` | Open the HTML report |

The browser suites write `e2e/reports/html` (the report, with a trace of every failure), `e2e/reports/junit.xml`
for CI tools, and `e2e/reports/artifacts` (screenshots and traces). Open a trace with
`npx playwright show-trace <file>`: it replays the test step by step, with the network calls and the app's log
attached.

In GitHub Actions, every push to `main` and every pull request runs the fast gate
([.github/workflows/room-booking.yml](../.github/workflows/room-booking.yml)) on Linux only: the doc check, the
API contract file check, lint and the type check first, then pytest with coverage in random order on parallel
workers with the contract check and its coverage report, and the diagram check with the browser suites in Chromium.
Pull requests also get the burn-in job: each changed spec 10 times. A final **Gate** job passes only when all of
them pass; it is the one check to require before merging. Everything that can fail for reasons outside the code
runs nightly instead ([.github/workflows/nightly.yml](../.github/workflows/nightly.yml)): pytest and the browser
suites on Windows, pytest on a newer Python, the browser tests in Firefox and WebKit, the dependency
audit, the OWASP ZAP scan, the load check, the container (it builds, serves and keeps its data) and the dev container. Each browser job uploads `e2e/reports/` as an artifact named
`room-booking-e2e-<os>`.

### Only the macOS tests

macOS is not part of the automatic runs: the project is developed on Windows, and macOS is not a supported platform (NFR-10).
The app and tests have run there, and can be tried again by hand.

macOS cannot be run in a virtual machine on Windows or Linux: Apple's licence allows it only on Apple hardware. GitHub's
macOS runners are such virtual machines, and free for a public repository, but sometimes none is available. The job then ends
as "cancelled" with "The job was not acquired by Runner": no test failed; try another version.

To run the pytest and browser jobs on macOS: **Actions → Nightly → Run workflow**, choose the branch, and under
*Everything, or only the macOS tests on this version* pick `macos-26` or `macos-15` (Apple silicon), or `macos-26-intel` or
`macos-15-intel`. Or from a terminal:

```sh
gh workflow run nightly.yml --ref main -f run=macos-15
```

### The OWASP ZAP scan

`python scripts/zap_scan.py` (needs Docker, about 5 minutes) starts the app on throwaway data and lets OWASP ZAP attack
every API operation as an administrator. The verdict and the full report go to `reports/zap/` at the repository root;
in GitHub Actions they are in the run summary and the `zap-report` artifact.

A scanner that was signed out or rate-limited also reports "no alerts", so the scan passes only when every operation
answered with success at least once and the app never answered 500. A new operation needs a request that works: add its
values to `scripts/zap_scan.py`, and check with `python scripts/zap_scan.py --dry-run` (no Docker, a few seconds; pytest
runs it too). To accept an alert after checking it against the code, add its exact variant (`alertRef`), its place and
the reason to `ACCEPTED`; the same rule still fails the scan anywhere else. `--self-check` scans a target with two planted weaknesses and passes only when
ZAP finds both; the on-demand audit runs it.

## 9. Practice

[EXERCISES.md](EXERCISES.md) has thirteen exercises, from finding a bug by hand to browser tests, with worked
[solutions](SOLUTIONS.md). They use the same defect list as section 7: `npm run practice` (in `e2e/`) switches one defect
on in your own copy, so you can check that your test notices it.
