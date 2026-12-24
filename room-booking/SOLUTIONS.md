# Solutions

**Spoilers.** Try the [exercises](EXERCISES.md) first.

The code is in three files that run with the normal test suites, so a solution that stops working is noticed:
[tests/test_exercise_solutions.py](tests/test_exercise_solutions.py) (4–7 and 13),
[e2e/tests/exercise-solutions.spec.ts](e2e/tests/exercise-solutions.spec.ts) (8, 9, 11 and 12) and
[e2e/features/exercise-solutions.feature](e2e/features/exercise-solutions.feature) (10). There are other good
answers. What counts is that yours passes on the normal app and fails with the bug on.

## Level 1

**1. Get to know it.** No fixed answer. Things worth having noticed: Cy can book only for people who made Cy their
delegate; the booking belongs to Ada, not to Cy; and a private booking shows others that the room is taken, but not why.

**2. The mysteries.** What you should have seen:

| Mystery | What is wrong | Why it matters |
| --- | --- | --- |
| 1 | The audit log's **Who** column shows `U-ADA` instead of a name | An auditor cannot tell who did something |
| 2 | **Check in** is offered on tomorrow's booking, and pressing it gives an error | The app offers something it will always refuse |
| 3 | Ada gets no notification when Fran replies | Nobody notices the answer; each side thinks the other is slow |
| 4 | After signing out, the unfinished booking is still in the page (`#dialog` in the developer tools) | The next person at that computer can read it |
| 5 | Two people can book the same room at the same time, if both opened the dialog while it was free | The one promise a booking system makes is broken |

Mysteries 1, 2 and 4 were real bugs in this app; they are E-07, E-04 and E-05 in [EXPLORATORY.md](EXPLORATORY.md).
Mystery 5 hides well because **Find a room** still shows the room as taken: only the last check, on the server, is gone.

**3. Kiln.** A good minimal list, all on a weekday inside London's opening hours and with few people, so that no other
rule gets in the way:

- 2 h 00 min: accepted (the limit)
- 2 h 15 min: refused (one step over)
- 2 h 15 min in a room without the special limit, such as Atlas: accepted, which shows the limit belongs to Kiln
- a 2 h booking changed to 2 h 15 min: refused, because rules checked only when creating are a classic gap

Check the *reason* of each refusal, not just that it was refused.

## Level 2

**4. Dune.** 1 and 2 people are accepted, 3 are refused with `CAPACITY_EXCEEDED`. Test 2 **and** 3: a test with 2 and 10
does not notice a limit that is off by one.

**5. Next to each other.** The case people forget is the booking *before* Ember's existing one: 09:00–10:00 is refused,
because its own cleaning would run into the meeting at 10:00. With `overlap-not-checked` on, exactly the three "refused"
cases fail. The "accepted" cases still pass, so a test with only those would have missed the bug.

**6. Nobody came.** At 10:14 nothing happens; at 10:15 the booking is released. Moving the clock and running the job
yourself makes this exact and instant. Booking the room again is the check that matters most to users: a status can say
"released" while the room is still blocked.

**7. Who may read this?** Ada and Fran can. Bo, Cy and Aud get **404**: a 403 would confirm that a request with this
number exists. Checking that the answer does not contain the message catches a leak that the status code hides.

## Level 3

**8. Two people.** Two traps. Helsinki is an hour ahead, so the time the page suggests has already passed there: choose
a later one. And after Cy, going to Fran's address changes only the part after `#`, which does not reload the page, so it
would still be Cy's: go to `about:blank` first.

**9. A test that lies.** `allTextContents()` reads the page once, at that moment. If the new floors have not arrived, it
reads nothing. The sleep is in the wrong place, and moving it would only make the failure rarer. The repaired test uses
`await expect(…).toBeVisible()`, which keeps looking until the answer is there. The first CI run of this project failed
in exactly this way, on Windows only. Lint reports the sleep, but not the single read, because the result goes through a
variable first: tools help, but reading the test still matters.

**10. In the business's words.** Two scenarios are enough: refused while it is being cleaned, accepted once it is clean.
"Buffer", "409" and "R-EMBER" don't belong in them.

## Level 4

**11. Waiting.** A test that only follows the happy path (join, cancel, claim) does not notice the broken button, because
in the end Bo may claim. The check that catches it is the one in between: while Ada still has the room, there is **no**
**Claim** button. Ask of every step not only "what should be here?" but also "what should not be here yet?"

**12. Every Monday.** *Skip* stores three bookings and says that one date was skipped. *All or nothing* stores none and
keeps the dialog open with the reason. The second is worth checking through the API: "nothing was created" is a claim, and
half a series left behind would be the bug.

**13. Bug, or not?** The old page wins: the newer close is undone, and its note no longer shows. Nobody
is warned, although replies and closing do refuse an outdated page (SUP-10 in [REQUIREMENTS.md](REQUIREMENTS.md)).

- *Not a bug:* reopening deletes nothing, the audit log keeps every step, and closing it again takes seconds.
- *A bug:* the person who asked is shown an open problem that is solved, and the rule is inconsistent.

A reasonable recommendation: low priority, and cheap to fix, because the version check already exists for the other two
actions. The solution's test records what the app does today. If the rule changes, that test should fail and be updated.
