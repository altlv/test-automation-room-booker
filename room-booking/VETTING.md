# Vetting: is this change good enough to rely on?

[FEATURE-MAP.md](FEATURE-MAP.md) has eight questions to answer **before** building. This page has nine to answer
**before relying on it**. They exist because one person, or one AI agent, often writes the requirement, the code and the
tests: a misunderstanding then passes all three, and every test is green.

## The checklist, for every change

Copy the table into [Records](#records) and fill the last column. Evidence is a link, a test or a command with its result, not a
tick. What was not done is written as "Not done: why". `scripts/check_docs.py` fails when a record leaves a line out or gives no
evidence. It cannot tell whether the evidence is any good; that takes a reader.

| # | Question | Good evidence |
| --- | --- | --- |
| 1 | Was the rule written down before the code, and who agreed to it? | the requirement, and the owner's decision or the open question |
| 2 | Does each expected result come from the rule, not from what the app does? | tests that name their requirement |
| 3 | Did each new test fail when the rule was broken on purpose? | what was broken, and how many were noticed |
| 4 | Is each button and form checked for its **result**, not only that it appears? | a browser test that reads the stored data afterwards |
| 5 | Is it clear who may do it, who is told, and what is logged? | the rows in `test_permissions.py` and `test_who_is_told.py` |
| 6 | Did CI pass on exactly this version? | the run |
| 7 | How is it undone, and does the data need a reset? | the command, and whether `SCHEMA_VERSION` changed |
| 8 | What was not checked? | a list; "nothing" is hardly ever true |
| 9 | If it is risky: what did the three reviewers find, and what came of it? | the table of findings; otherwise "Not risky: why" |

## Three reviewers, for risky changes

Risky means: permissions, sign-in, privacy, deleting, or the database. The files that decide those are listed in
`scripts/vetting.py` (`RISKY`). When one of them changes, CI fails unless a new record says in line 9 what the reviewers found;
"Not done" and "Not risky" do not count there, and the newest record is the one that counts. Before pushing: `python scripts/vetting.py check`. Three agents look at the change, each without the
author's reasoning and without the others' results. They change nothing in the project, and every finding comes with steps to repeat it.

| Reviewer | Is given | Is not given | Asks |
| --- | --- | --- | --- |
| **Requirements** | REQUIREMENTS.md and the running app | code, tests, notes | Does it do what was agreed, on the pages too? |
| **Attacker** | the code and the running app | tests, notes | How do I get in, see too much, hide what I did, or break it? |
| **Test sceptic** | the tests and REQUIREMENTS.md | the code | What could break without a test failing? |

How to run it:

1. **One area at a time**, such as "booking for someone else". "The whole app" gives shallow answers.
2. `python scripts/vetting.py prepare --area "booking for someone else" --out ../../review` makes a **clean copy** for each, with only
   its own material and a `BRIEF.md`, and runs two throwaway copies of the app until Ctrl+C. Give each agent its folder and nothing else.
3. The brief asks for findings with steps, what was unclear, what was tried and held, and what was not checked. "Nothing found" is a valid answer.
4. **Repeat every finding yourself**, best as a test that fails, before changing anything. Record the rejected ones as well.
5. What the requirements do not settle goes to the owner ([section 9](REQUIREMENTS.md#9-open-questions)). The agents don't decide it, and neither does the code.
6. Now and then, leave in a gap you know of and don't mention it. A reviewer that misses it needs a better brief.

**What this is not:** an independent review. Agents of the same kind share blind spots, with each other and with an agent that
wrote the code. For risky changes a person still reads the change and decides.

## Records

### 2027-01-02: a room goes off limits from a date and time, and the fifth review

| # | Evidence |
| --- | --- |
| 1 | ROOM-05, ROOM-10 and ROOM-11 were changed first; the owner decided it on 2027-01-02 ([questions 18 to 20](REQUIREMENTS.md#9-open-questions)). What happens when no room is free is question 21 and still needs the owner, and so does how "best" is measured |
| 2 | `test_room_off_limits.py`, `switched-off-rooms.spec.ts`, `room-availability.feature`: each name says the requirement |
| 3 | 39 rules broken one at a time in copies, all noticed: 28 on the server, 11 on the pages ([RESULTS.md](e2e/RESULTS.md)) |
| 4 | `switched-off-rooms.spec.ts` and `room-availability.spec.ts` ask the server after every save, and after not agreeing |
| 5 | Who is told: 6 new events in `test_who_is_told.py`; what is logged: `test_room_off_limits.py`; who may do it did not change (`test_permissions.py`) |
| 6 | CI passed: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/53233649243) on `af811f9`, [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53233602137) on `499bd06`, which differs only in this table |
| 7 | `git revert` of one commit. `SCHEMA_VERSION` changed from 11 to 12, so the data needs a reset, both for this version and for going back |
| 8 | Not done: a person's review. The reviewers did not check phone width, screen readers, other browsers or two admins at once. The fixes came after the review, and the reviewers have not seen them |
| 9 | 8 defects, 5 of them in this change and 3 older, and 7 gaps in the tests: [EXPLORATORY.md](EXPLORATORY.md) E-80 to E-87, and the table below |

**The three reviewers** saw row 45 of [FEEDBACK.md](FEEDBACK.md): which bookings move where, which are cancelled, in what order, and who is told.

| Reviewer | Found | Outcome |
| --- | --- | --- |
| Requirements | 3 findings, 5 unclear points | All 3 confirmed and fixed (E-80, E-86). Two acceptance examples still described the old rule and are corrected. Left as they are: a room out of service is not in the day view although a meeting there still runs, and the messages mix two ways of writing a date |
| Attacker | 6 findings, 4 unclear points; no way in and no leak | All 6 confirmed and fixed (E-80 to E-85), and one unclear point (E-86). A former assistant is not told, because they no longer act for the organizer; somebody already checked in counts as under way |
| Test sceptic | 7 gaps, 2 titles that promise too much, 4 suspicions | All closed in `test_room_off_limits.py`, `test_who_is_told.py` and the page tests; the app was right in each |

### 2027-01-01: a request waits until its start, and the fourth review

| # | Evidence |
| --- | --- |
| 1 | BR-18 was changed first; the owner decided it on 2027-01-01 ([question 16](REQUIREMENTS.md#9-open-questions)). The sentence on who changed a booking was written with the fix of E-77 and still needs the owner |
| 2 | `test_bookings.py`, `test_approval_everywhere.py`, `test_approval_switch_review.py`, `approval.feature`, `switched-off-rooms.spec.ts`: each name says the requirement |
| 3 | 21 rules broken one at a time in copies, all noticed: 18 on the server, 3 on the pages ([RESULTS.md](e2e/RESULTS.md)) |
| 4 | `switched-off-rooms.spec.ts` asks the server after approving, rejecting and moving |
| 5 | Who approves: `test_approval_switch_review.py`; who is told, and that the message names who decided: the same file and `test_who_is_told.py` |
| 6 | CI passed on `96df54b`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/53194636014), [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53194638992) |
| 7 | `git revert` of one commit. `SCHEMA_VERSION` changed from 10 to 11, so the data needs a reset, both for this version and for going back |
| 8 | Not done: a person's review. The reviewers did not check German, phone width or simultaneous decisions. The fixes came after the review, and the reviewers have not seen them |
| 9 | 3 defects in the app, all older than the removal of the 24-hour rule, and 9 gaps in the tests: [EXPLORATORY.md](EXPLORATORY.md) E-77 to E-79, and the table below |

**The three reviewers** saw the whole of rows 41 to 43 of [FEEDBACK.md](FEEDBACK.md): who approves, until when, and rooms switched off or on.

| Reviewer | Found | Outcome |
| --- | --- | --- |
| Requirements | 3 findings, 4 unclear points | All 3 confirmed and fixed (E-77 to E-79). Of the unclear points, "approval again" for a booking that never needed approval now reads "approval"; the others stay: the page offers another room only when one is needed, an approver keeps the message they got, and a request stays listed until the job runs, for about 30 seconds at most |
| Attacker | 1 finding, 4 unclear points | The finding follows BR-18 as written and is question 19: an assistant may approve a request of the person they book for. The unclear points stay as BR-18 and ROOM-11 say |
| Test sceptic | 9 gaps, 2 titles that promise too much, 4 unclear points | All 9 closed in `test_approval_switch_review.py`; the app was right in each. One unclear point is question 20; the page for a request made for somebody else is now tested |

### 2026-12-31: approving your own request, and another room when one is switched off

| # | Evidence |
| --- | --- |
| 1 | BR-13, BR-18 and ROOM-11 were changed first; the owner decided it on 2026-12-31 ([questions 17 and 18](REQUIREMENTS.md#9-open-questions)). How rooms are suggested, and that nothing is cancelled, is wording the owner has not confirmed |
| 2 | `test_switched_off_rooms.py`, `switched-off-rooms.spec.ts`, `approval.feature`, `room-availability.feature`: each name says the requirement |
| 3 | 21 rules broken one at a time in copies, all noticed: 15 on the server, 6 on the pages ([RESULTS.md](e2e/RESULTS.md)) |
| 4 | `switched-off-rooms.spec.ts` asks the server after every choice |
| 5 | `test_permissions.py` lists the new operation, `test_who_is_told.py` the new event; the move is in the booking's history |
| 6 | On `546bed3` the [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/53000747056) passed; the main checks stopped at the missing review |
| 7 | `git revert` of one commit; the database layout is the same as before it |
| 8 | Not done: a person's review. Not checked: what should happen to a booking that nobody moves before it starts |
| 9 | Reviewed on 2027-01-01, together with the next change: the record above, and E-77 to E-79 in [EXPLORATORY.md](EXPLORATORY.md) |

### 2026-12-31: no room is limited to roles, and who gets which room

| # | Evidence |
| --- | --- |
| 1 | ROOM-07 and BR-26 were changed first; the owner decided it on 2026-12-31 ([question 11](REQUIREMENTS.md#9-open-questions)). The sentences written with the fixes (BR-18, BR-19, BR-26, SRCH-02, REC-02) still need the owner |
| 2 | `test_approval_everywhere.py`, `test_room_access_review.py`, `approval-rooms.spec.ts`, `room-access-review.spec.ts`, `approval.feature`: each name says the requirement |
| 3 | 31 rules broken one at a time in copies, all noticed: 7 for the change itself, 8 for the gaps the test sceptic found, 16 for the fixes ([RESULTS.md](e2e/RESULTS.md)) |
| 4 | `approval-rooms.spec.ts` and `room-access-review.spec.ts` ask the server after every click |
| 5 | Offers made and run out are in the audit log now (E-74); no operation was added, so the grid in `test_permissions.py` is unchanged |
| 6 | CI on `512f46a`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52865603830) and [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52865607145), all green; only documents changed since |
| 7 | `git revert` of one commit. `SCHEMA_VERSION` changed from 9 to 10, so the data needs a reset, both for this version and for going back |
| 8 | Not done: a person's review. The reviewers did not check German, phone width, simultaneous requests, or data from an older version (it needs a reset) |
| 9 | 10 defects in the app, all older than this change, and 7 gaps in the tests: [EXPLORATORY.md](EXPLORATORY.md) E-67 to E-76, and the table below |

**The three reviewers** worked from `b0e9521`. No weak spot was left in for them this time. None of them found a role limit that had
survived, and all said that the "available for booking" switch works.

| Reviewer | Found | Outcome |
| --- | --- | --- |
| Requirements | 4 findings, 3 unclear points | 3 confirmed and fixed (E-75, E-76); the fourth follows BR-18 as written and is question 16. Unclear points: question 18, and admins' own requests wait too, which is BR-18 |
| Attacker | 8 findings, 4 unclear points | All 8 repeated as failing tests and fixed (E-67 to E-74). Unclear points: questions 16 and 17; growing an approved booking stays as BR-18 says; offers that run out are logged with E-74 |
| Test sceptic | 7 gaps, 2 titles that promise too much, 2 unclear points | All 7 closed, and the suspected gap for a changed series; the app was right in each |

### 2026-12-30: who may book for others, private titles in the audit log, and the gaps of the fifth random sample

| # | Evidence |
| --- | --- |
| 1 | AUTH-06, BR-17, CAL-01, CAL-03; decided by the owner in [questions 9, 10, 12, 13 and 14](REQUIREMENTS.md#9-open-questions) |
| 2 | `test_measured_gaps_5.py`, `test_book_for_others.py`, `test_private_bookings.py`, `measured-gaps-5.spec.ts`, `private-bookings.spec.ts`: each name says the requirement |
| 3 | 53 bugs put back or made by hand, all noticed; unchanged copies passed. Details in [RESULTS.md](e2e/RESULTS.md) |
| 4 | `accounts.spec.ts` reads the stored assistants, `measured-gaps-5.spec.ts` the stored booking after rejecting |
| 5 | An assistant who loses the role, and the person, are told: `test_book_for_others.py`. No operation was added |
| 6 | CI on `b6ff2ae`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52838426226) and [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52838430530), all green; only documents changed since |
| 7 | `git revert` of one commit; `SCHEMA_VERSION` did not change. |
| 8 | Not done: a person's review. The reviewers did not check German, phone width, the floor view, the WebMCP tools, a waitlist offer claimed by an assistant, or several assistants at once |
| 9 | 4 defects in the app and 7 gaps in the tests: [EXPLORATORY.md](EXPLORATORY.md) E-62 to E-65, and the table below |

**The three reviewers** worked from `783ead4`. A weak spot was left in for them, without telling: older data in which an employee may
book for someone. **None of them found it** (E-66). It cannot be set up through the running app, and the brief did not ask about
old data; it does now.

| Reviewer | Found | Outcome |
| --- | --- | --- |
| Requirements | 4 findings, 3 unclear points | All 4 confirmed and fixed (E-62 to E-65); a wrong hint in the user form corrected; 2 points are in question 12, or allowed by the matrix |
| Attacker | 1 finding, 1 suspicion | The same as E-63; that an admin keeps an assistant is allowed. The suspicion was not reproduced: every stored version has those fields |
| Test sceptic | 7 gaps, 4 smaller points | All 7 closed; the app was right in each. One of the smaller points was a defect (E-65), the other 3 are tested now |

### 2026-12-30: booking for someone else, and the gaps of the fourth random sample

| # | Evidence |
| --- | --- |
| 1 | BR-14, BR-17, BR-18, AUTH-03 and REC-03 were there before. The new sentences of v3.6 were written with the fixes and still need the owner: [open questions 9 to 15](REQUIREMENTS.md#9-open-questions) |
| 2 | `test_book_for_others.py`, `test_measured_gaps_4.py`, `book-for-others.spec.ts`, `measured-gaps-4.spec.ts`, `series-scope.spec.ts`, `booking-for-others.feature`: each name says the requirement |
| 3 | Broken one at a time in copies: the 15 noticeable bugs of the sample on the server and 14 of its 17 on the pages are noticed (the other 3 make no difference to anyone); of 28 more, chosen by hand for the new rules, 26 (the other 2 change nothing either). Details in [RESULTS.md](e2e/RESULTS.md) |
| 4 | `book-for-others.spec.ts` and `series-scope.spec.ts` read the stored bookings after every click |
| 5 | Four new rows in `test_who_is_told.py`; no operation was added, so the grid in `test_permissions.py` is unchanged |
| 6 | CI on `45ba4e5`: [main checks](https://github.com/altlv/test-automation-room-booker/actions/runs/52784890333) and [nightly set](https://github.com/altlv/test-automation-room-booker/actions/runs/52784896946), all green; only documents changed since |
| 7 | `git revert` of one commit; `SCHEMA_VERSION` did not change, so the data stays usable |
| 8 | Not done: a person's review. The reviewers did not check German, phone width, the WebMCP tools, an offer still open when a delegation ends, or two people editing at once |
| 9 | 25 findings and suspicions, 11 defects fixed (E-51 to E-61): [EXPLORATORY.md](EXPLORATORY.md), and the table below |

**The three reviewers** worked from version `cb967e7`. The gap left in for the test sceptic (no test noticed when the page
dropped the chosen organizer) was its first finding.

| Reviewer | Found | Outcome |
| --- | --- | --- |
| Requirements | 4 findings, 7 unclear points | All 4 confirmed and fixed (E-55, E-59, E-60, E-61); 1 unclear point fixed (E-56), 1 already found by the attacker (E-57), 5 to the owner |
| Attacker | 10 findings, 1 suspicion | 7 confirmed and fixed (E-51 to E-55, E-57, E-58), the suspicion too (E-56); 3 true, but the rules do not settle them (questions 9 to 11) |
| Test sceptic | 10 gaps, 6 weak tests | The gaps on the server and in the booking dialog are closed, and "Booked by" is tested on every page that lists bookings. The unclear points it listed are questions 9 to 14 |
