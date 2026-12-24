# Exercises

Thirteen exercises, from finding a bug by hand to arguing about a rule. Each one says what to do and how to check
your own answer. Worked solutions are in [SOLUTIONS.md](SOLUTIONS.md); try first.

| Level | Exercises | You need |
| --- | --- | --- |
| 1. Find it by hand | 1–3 | A browser |
| 2. API tests | 4–7 | Some Python |
| 3. Browser and BDD tests | 8–10 | Some TypeScript |
| 4. Harder | 11–13 | The levels before |

## Before you start

**In the browser, nothing to install:** open the repository in
[GitHub Codespaces](https://codespaces.new/altlv/test-automation-room-booker). It sets everything up, starts the app
and opens it in a tab. It needs a GitHub account and uses that account's Codespaces allowance.

**On your own machine:** follow the [quick start](../README.md#quick-start), then start the app as
[stop 0 of the tour](TOUR.md#0-start-the-app) says. For levels 3 and 4 also run `npm ci` and
`npx playwright install chromium` in `e2e/`.

The exercises assume that start: demo data, and the clock frozen at Monday 4 January 2027, 09:30. The people and
passwords are in [stop 1 of the tour](TOUR.md#1-sign-in). In a codespace, press Ctrl+C in the terminal that runs the
app to stop it; `bash .devcontainer/start-app.sh` starts it again, and `--fresh` brings back the original data.

Keep your own tests in new files: `tests/test_practice.py` for pytest, `e2e/tests/practice.spec.ts` for Playwright
and `e2e/features/practice.feature` for BDD.

### Switching a bug on

Some exercises put a known bug into your copy of the app. Run these in `e2e/`:

```sh
npm run practice -- mystery 1                 # a hidden bug, 1 to 5: you find it
npm run practice -- start approval-skipped    # a named bug: does your test catch it?
npm run practice -- reveal                    # give up: say what the bug is
npm run practice -- stop                      # put the app back to normal
```

Restart the app after switching a bug on or off, then reload the page. (Tests start their own app, so they need no
restart.) Only one bug can be on at a time. The app never contains these bugs unless you switch one on, and `stop`
puts the changed file back exactly as it was. `git diff` and `e2e/scripts/` would show you the answer, so don't look.

A test is good when it passes on the normal app **and** fails with the bug on. Always check both.

---

## Level 1: find it by hand

### 1. Get to know it

Do stops 1 to 4 of the [tour](TOUR.md). Then spend 15 minutes on this charter:

> Explore **booking for someone else** as Cy and Ada, to find out who can see, change and cancel what.

Write down what you tried, what surprised you and what you would ask the product owner.
**Check:** compare your notes with the rules for delegates in [REQUIREMENTS.md](REQUIREMENTS.md).

### 2. Five mystery bugs

Switch on mysteries 1 to 5, one after the other. For each, find what is wrong by using the app, and write a bug report:
steps, expected result, actual result, and who is affected. The hints say where to look, not what is wrong.

| Mystery | Difficulty | Hint |
| --- | --- | --- |
| 1 | easy | Aud wants to know who did what |
| 2 | easy | Ada looks at her bookings for tomorrow |
| 3 | medium | Fran answers Ada's question. How does Ada find out? |
| 4 | hard | Ada starts a booking, changes her mind and signs out on a shared computer. You need the browser's developer tools |
| 5 | hard | Two people, two browser windows, one room |

**Check:** `npm run practice -- reveal`. Then `stop`.

### 3. Design before you automate

The **Kiln** room (West Lab, London) can be booked for 2 hours at most. Without running anything, list the smallest
set of bookings that would convince you that this rule works. Think about limits, time zones and which other rules
could refuse the booking first and fool you.
**Check:** compare your list with the one in the solutions, then try yours in the app.

## Level 2: API tests (pytest)

Read [section 5 of the testing guide](TESTING-GUIDE.md#5-one-example-per-layer) first. A test file can start like this:

```python
from tests.conftest import assert_error, booking


def test_ada_can_book_boreal(ada):
    assert ada.post('/bookings', json=booking()).status_code == 201
```

`booking()` is a valid request for Boreal on Tuesday, 10:00 to 11:00. Change any part of it: `booking(roomId='R-DUNE')`.
Run your file, from `room-booking/`, with `../.venv/bin/python -m pytest tests/test_practice.py` (Windows:
`..\.venv\Scripts\python`).

### 4. The limits of a small room

**Dune** seats 2. Test the number of people at its limits. Also check that a refused booking left nothing behind.
**Check:** no ready-made bug this time. In `booking/bookings.py`, find the line marked `# BR-04` and allow one person
too many. Your test must fail. Undo it with `git checkout booking/bookings.py`.

### 5. Right after each other

Two bookings may touch, but not overlap. **Ember** also needs 15 minutes of cleaning after every booking. Write one
parametrised test for Atlas (no cleaning) and Ember that covers bookings before and after an existing one.
**Check:** `overlap-not-checked`.

### 6. Nobody came

If nobody checks in, a booking is released 15 minutes after its start. Test it without waiting 15 minutes: `set_clock`,
`run_job` and `outbox` in `tests/conftest.py` help. Check both sides of the limit, that the organiser is told, and that
someone else can then book the room.
**Check:** `no-show-never-released`.

### 7. Who may read this?

Ada sends a support request. Test, for each of the five people, whether they can read it. What should the answer be for
someone who may not: 403 or 404? Why?
**Check:** `support-others-can-read`.

## Level 3: browser and BDD tests (Playwright)

A test file can start like this. `signIn` opens a page as someone; `as` gives you the same person's API, to check what
was really stored:

```ts
import { expect, test, TODAY } from '../support/fixtures.ts';

test('Ada sees the rooms', async ({ page, signIn }) => {
  await signIn('ada', '#/find');
  await expect(page.getByTestId('room-row').filter({ hasText: 'Cedar' })).toBeVisible();
});
```

Run it, from `e2e/`, with `npx playwright test practice --project e2e`. Add `--ui` on your own machine to watch it.

### 8. Two people, one booking

Cy books the **Aurora boardroom** on the page. It must wait for approval. Fran approves it on her page. Check the stored
status through the API after each step.
**Check:** `approval-skipped`.

### 9. A test that lies

This test passes. It is also broken:

```ts
import { expect, test, TODAY } from '../support/fixtures.ts';

test('the floor view shows the other building after the address changes', async ({ page, signIn }) => {
  await signIn('ada', `#/floors?buildingId=B-HQ&date=${TODAY}&start=09:00&end=10:00`);
  await page.waitForTimeout(500);
  await page.goto(`/#/floors?buildingId=B-NORTH&date=${TODAY}&start=09:00&end=10:00`);
  const rooms = await page.getByTestId('floor-room').allTextContents();
  expect(rooms.join()).toContain('Aurora boardroom');
});
```

Make it fail without touching the app, by making the server's answer slow: add this as the first line of the test.

```ts
await page.route('**/api/v1/rooms?*', async (route) => { await new Promise((r) => setTimeout(r, 500)); await route.continue(); });
```

Explain what goes wrong, then repair the test so that it passes with the slow answer too, without any sleep in the test.
**Check:** `npx playwright test practice --project e2e --repeat-each 10` passes, and so does `npm run lint`.

### 10. In the business's words

Write a BDD feature for Ember's cleaning time that a facility manager could read and approve. Every step you need already
exists in [e2e/steps/room-booking.steps.ts](e2e/steps/room-booking.steps.ts), so you write only the feature file.
Run it with `npx bddgen` and then `npx playwright test practice --project bdd`.
**Check:** `overlap-not-checked`. Then read your scenarios aloud. Is there a word only a programmer would use?

## Level 4: harder

### 11. Waiting for a room

Ada has Cedar. Bo joins the waitlist on **Find a room**; Ada cancels; Bo claims the room on the **Waitlist** page. Do
Bo's part in the browser and Ada's through the API.
**Check:** break it by hand again. In `static/js/views-bookings.js`, find `e.status === 'offered' ?` and replace it with
`true ?`. Bo can now press **Claim** while the room is still Ada's. Does your test notice? Undo it with
`git checkout static/js/views-bookings.js`.

### 12. Every Monday, except one

Ada books Cedar for four Mondays in the browser, but Bo already has the third. Test both choices under **If some
dates are taken**. What must be stored in each case?
**Check:** `overlap-not-checked`.

### 13. Bug, or not?

Two admins have the same closed support request open. One of them reopens it, deals with it and closes it again with a new
note. The other still sees the old page and presses **Reopen**. Find out what happens, then decide: is this a bug? Write
down what you would recommend, and what it would cost.
**Check:** there is no single right answer. The solutions discuss it.

## After that

- Run the whole audit, `node scripts/negative-controls.mjs`: it puts in every known bug, one at a time, and shows which
  tests notice. It takes well over an hour on one machine.
- Put in a bug of your own and see which layer notices: pytest, the browser tests or BDD. None? Then you have found a
  gap worth a test.
- Add a phone to `playwright.config.ts` (`devices['Pixel 7']`) and see which browser tests break, and whether the test
  or the app is to blame.
