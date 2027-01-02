# Feature map: what has to be true for a feature to work

A rule is easy to add in one place and forget in another. On 2026-12-27 booking a room that was out of service was
refused correctly, while the waitlist still offered that room to people. 492 passing tests had not noticed, because
each tested its own feature. This page is the way of thinking that finds such things **before** they are built, and
[`tests/test_preconditions.py`](tests/test_preconditions.py) is the part of it that runs.

## Before building a feature: eight questions

Copy this list into the ticket, and answer it from [REQUIREMENTS.md](REQUIREMENTS.md), not from the code.

1. **Objects.** What must already exist? (To book: a building, a floor, a room, a person.)
2. **State.** Which state must each of them be in? (Room in service, person active.)
3. **Moment.** What must be true right now? (Open, not taken, not in the past, within the person's limits.)
4. **Who.** Who may do it, for whom, and who may only look?
5. **Ways in.** Which other features lead to the same result? Each needs the same checks. (Book, move, series, waitlist.)
6. **Knock-on.** What else depends on what this changes, and what should happen to it? See the chain below.
7. **Way back.** Can it be undone, and what does not come back?
8. **Proof.** Which test fails if each answer stops being true? Try it: break the code and look.

A question without an answer is a missing requirement. Write the rule down, or list it as open
([REQUIREMENTS.md, section 9](REQUIREMENTS.md#9-open-questions)); never let the code decide in silence.

## What depends on what

```mermaid
flowchart LR
  building[Building] --> floor[Floor] --> room[Room]
  building --> closure[Closure]
  room --> maintenance[Maintenance block]
  room --> booking[Booking]
  room --> wait[Waitlist entry]
  person[Person] --> booking
  person --> wait
  person --> key[API key]
  person --> delegation[Delegation]
  booking -- "frees a slot" --> wait
  wait -- "claimed" --> booking
  booking --> note[Notification]
  wait --> note
```

## Can this slot be booked?

The one question most features share. `slot_problem` in `booking/rooms.py` answers it, with these reasons:

| Reason | What it means | Requirement |
| --- | --- | --- |
| `inactive` | The room is out of service | ROOM-05 |
| `outside-dates` | Before the room's first day or after its last | ROOM-10 |
| `not-bookable` | The room is off limits: switched off, at once or from a date and time | ROOM-11 |
| `closed-day` | The building is closed on that weekday | BR-08 |
| `outside-opening-hours` | Before opening or after closing | BR-07 |
| `closure` | A holiday or partial closure | CLOS-02 |
| `past` | The time has started or gone | BR-09 |
| `too-long` | Longer than the room, or the office, allows | ROOM-07, CONF-01 |
| `maintenance` | A maintenance block | ROOM-06 |
| `booked` | Someone else has it: the only reason that has a waitlist | BR-10, BR-26 |

The person matters too: their role (ROOM-07), number of upcoming bookings and hours per day (BR-15), and how many people come
(BR-04). Those are checked when booking, not when searching.

**The grid.** `test_preconditions.py` tries every reason against every way of coming by a slot: book, book as admin, move a
booking, series, search, "Find a time", day view, join the waitlist, get an offer, claim an offer. Add a reason to
`REASONS` without a row in the grid, and the first test fails. The doc check fails if the table above misses one.

## Down the chain: when something goes

"Goes" is never a real delete, except for closures (the audit log keeps those).

| What goes | Refused when | Bookings | Waitlist | Comes back when undone |
| --- | --- | --- | --- | --- |
| Floor (ROOM-09) | a room is on it, in service or not | – | – | the floor |
| Room out of service (ROOM-05) | – | confirmed ones moved to the best free room, or cancelled when there is none; then open requests cancelled; people told | entries closed, people told | the room; not its bookings or entries |
| Room's dates shortened (ROOM-10) | bookings fall outside, until the admin confirms | those outside moved or cancelled in the same way, people told | entries outside closed, people told | the dates; not the bookings or entries |
| Opening hours shortened (CONF-02) | bookings fall outside, until the admin confirms | those outside cancelled, people told | no offers for that time | not the bookings |
| A booking rule tightened (CONF-01) | the daily limit would be below the longest booking | all stay | places kept | the rule |
| A permission taken away (AUTH-08) | – | what the person already did stays | – | give it again |
| Room off limits from a date and time (ROOM-11) | – | those past it moved or cancelled in the same way, people told | places kept, open offers withdrawn, people told | new bookings and offers; not what was moved or cancelled |
| Closure added (CLOS-03) | bookings fall in it, until the admin confirms | those in it cancelled, people told | no offers for that time | not the bookings |
| Maintenance added (ROOM-06) | – | listed; the admin keeps or cancels them | no offers for that time | the time |
| Person deactivated (AUTH-06, AUTH-07) | it is yourself | future ones they organize cancelled; taken off other people's future meetings, organizers told | their entries closed, the next in line gets the offer | the account; not its bookings, entries, invitations, API keys, calendar link or delegations |
| Booking cancelled (BR-13) | it is over or already cancelled | – | first in line gets the offer | nothing: book again |

A meeting under way always goes on. Buildings cannot be removed.

## Features, taken apart

| Feature | Must exist first | Must be true at that moment | States | What it sets off |
| --- | --- | --- | --- | --- |
| Book (BR-01 to BR-20) | room, person | the slot can be booked; within limits; not already sent (`requestKey`) | → `active` or `pending` | notifications, audit |
| Approve a request (BR-18) | booking that waits | it is not your own, unless you are an admin; same version | `pending` → `active` | people told, audit |
| Move a booking, also to another room (BR-13) | booking | it has not started; the new slot can be booked; same version | `active` ↔ `pending` | the old slot goes to the waitlist |
| Approve (BR-18) | pending booking | somebody with the permission decides, before the start at the latest | `pending` → `active`, `rejected` | a rejected slot goes to the waitlist |
| Check in (CHK-01) | active booking | 10 min before to 15 min after the start | `active` → `checked_in` | no release |
| Release a no-show (CHK-02) | active booking | nobody checked in 15 min after the start | `active` → `released` | the rest of the slot is free |
| Waitlist (BR-22, BR-25, BR-26) | a booking by someone else, person | the person could book the slot if it were free | `waiting` → `offered` → `claimed`, `expired`, `left` | an offer for 30 minutes |
| Series (REC) | room, person | each date can be booked, or is skipped and named; to change several, the date itself stays | one booking per date | as for booking |
| Acting for someone (BR-14, AUTH-06) | both people | an admin gave the right; the organizer may book at all | given → taken away, or ended by leaving or a role as auditor | both are told; bookings already made stay; old private titles close again |
| Search by name (SRCH-08) | rooms, bookings | the person may read what is searched | – | nothing; it only shows |
| Closure (CLOS) | building | an admin confirms when bookings are hit | – | see the chain |
| Room and floor admin (ROOM) | building, floor | an admin; the floor exists and is not removed | in service, out of service; on, off; dates | see the chain |
| API key (AUTH-05) | person | signed in; the key is shown once; the account is active | valid → revoked | audit: who, when, which key; never the key |
| Account (AUTH-09) | another facility admin, to change an admin | a facility admin; one admin is left | active ↔ inactive; open → locked → open; employee, assistant, admin, auditor | sessions, API keys, bookings, permissions; the person is told |
| Permission (AUTH-08) | an employee or assistant | an admin gives it | given → taken away, or ended by a new role or leaving | the person is told; the API follows at once, an open page with the next answer from the server (AUTH-10) |
| Booking rules (CONF-01) | – | the `settings` permission; the rules fit together | default → changed → default | new bookings, the pages |
| Audit entry (AUD) | the change it records | its action has a category (AUD-05), or the change itself is refused | written once, never changed | nothing |
| Support request (SUP) | person | – | `open` ↔ `answered` → `closed` | notifications to both sides |

## Looking back at what already existed

Going through the features above with the eight questions on 2026-12-27 found, in code that all tests passed:

| Question that found it | What was wrong | Now |
| --- | --- | --- |
| Knock-on | A removed room was offered to its waitlist (E-34) | fixed |
| Knock-on | A closed building's cancelled slots were offered (E-35) | fixed |
| State | A deactivated person kept their place, and the next in line waited 30 minutes for nothing (E-36) | fixed |
| Moment, who | People could wait for a slot under maintenance, a room they may not book, or their own booking (E-37) | fixed |
| Knock-on, way back | A deactivated person's API keys and calendar link worked again when the account did; they stayed invited to other people's meetings and stayed listed as an assistant (E-39) | fixed: AUTH-07 |
| Knock-on | New columns in the rooms table broke the load check, which writes into that table directly; only the nightly run noticed (E-40) | fixed, with a quick test |

## The other two shared questions

**May this person do it?** `tests/test_permissions.py` calls every managed operation of the API as every kind of person: not
signed in, an employee, an employee with each single permission, an auditor, an admin. An operation of the API that is in none
of its lists fails the first test, so a new endpoint cannot be added without saying who may use it.

**Who is told?** `tests/test_who_is_told.py` has one row per thing that happens, with exactly the people who must hear of it, and
runs each a second time with notifications switched off. A new type of notification without a row fails the first test. Its
first run found that people invited to a booking were not told when it was rejected or released (E-41).
