# A guided tour

Twenty to thirty minutes, clicking through the app as the people who use it: an employee, an assistant, a facility
admin and an auditor. Each stop says what to do, what you should see, and where to poke if you are a tester.

Everything here runs against fixed demo data and a frozen clock, so your screen should match the text and the
pictures. Every claim the tour makes is checked by [tests/test_tour.py](tests/test_tour.py); if the app and the tour
ever disagree, that test fails. The pictures come from `npm run tour-screenshots` (in `e2e/`).

## 0. Start the app

From the repository root, after the [quick start](../README.md#quick-start) install:

Windows (PowerShell):

```powershell
cd room-booking
$env:APP_NOW = '2027-01-04T09:30'; $env:ENABLE_TEST_API = '1'; $env:RUN_SCHEDULER = '0'
..\.venv\Scripts\python run.py --reset --profile demo
..\.venv\Scripts\python run.py
```

macOS or Linux:

```sh
cd room-booking
export APP_NOW=2027-01-04T09:30 ENABLE_TEST_API=1 RUN_SCHEDULER=0
../.venv/bin/python run.py --reset --profile demo
../.venv/bin/python run.py
```

Open http://127.0.0.1:8765. What those settings do:

- `APP_NOW` freezes the clock at **Monday 4 January 2027, 09:30** office time (Berlin). The header says
  "frozen clock".
- `--profile demo` adds sample bookings for **Tuesday 5 January**, one boardroom booking waiting for approval on
  Wednesday, and two support requests.
- `ENABLE_TEST_API` lets you move the clock in stop 8. `RUN_SCHEDULER=0` stops background jobs from changing things
  behind your back; in stop 8 you run them by hand.

To start over at any point, stop the server (Ctrl+C) and run both commands again.

## 1. Sign in

![Sign-in page](docs/tour/01-sign-in.png)

The demo accounts are listed on the page. Every password is `<username>-demo-pass`, for example `ada-demo-pass`.

| Person | Username | Role | What they can do |
| --- | --- | --- | --- |
| Ada Lindqvist | `ada` | employee | Book rooms for herself, manage her own bookings |
| Bo Marsh | `bo` | employee | The same; Ada's colleague |
| Cy Okafor | `cy` | assistant | Book for Ada, and book the boardroom |
| Fran Duval | `fran` | facility admin | Everything: approvals, rooms, closures, users, reports, support |
| Aud Kaur | `aud` | auditor | See everything, change nothing |

**Try:** a wrong password five times. The account locks for 15 minutes. A username that doesn't exist locks the same
way, so the page never reveals which usernames are real.

## 2. Find a room (as Ada)

Sign in as `ada`. You land on **Find a room**. Set the date to `05/01/2027` (Tuesday 5 January), 10:00 to 11:00, and search. Every date field takes dates
day first, DD/MM/YYYY, whatever language your browser uses.

![Find a room, Tuesday 10:00 to 11:00](docs/tour/02-find-a-room.png)

Dune, Boreal and Ember are free. **Atlas** and **Cedar** are booked: Ada's own pairing session holds Atlas from
09:30, and the sprint review holds Cedar until 10:30. Booked rooms offer **Join waitlist** instead of **Book**.

**Try:**
- Tick equipment or accessibility filters, or raise the number of people: rooms that don't fit drop out.
- Open **Find a time** to search across several days.
- Change the building to North Office (Helsinki) or West Lab (London). Each building has its own time zone and
  opening hours, and the times you see are that building's local time.

## 3. Try to break the rules

Click **Book** on a room and fill in the dialog. These are the rules the tour checks; the app has 23
(see [REQUIREMENTS.md](REQUIREMENTS.md), BR-01 to BR-23).

![Booking refused: too many people](docs/tour/03-booking-refused.png)

| Try this (Tuesday) | What happens |
| --- | --- |
| Dune (2 seats) for 3 people | Refused: "Dune holds 2 people, 3 requested" |
| Boreal 10:00–11:00 as Ada, then Boreal 10:30–11:30 as Bo | Ada's is booked; Bo's is refused because the room is taken |
| Boreal 11:00–12:00 as Bo, right after Ada's | Booked: back-to-back is fine, overlapping is not |
| Any room from 21:00 to 22:00 | Refused: rooms can be booked from 07:00 to 21:30 |
| Saturday 9 January | Refused: no bookings at weekends |
| Ember 16:00–17:00 | Refused: Ember keeps 15 minutes free after the 14:00–16:00 booking for cleaning |
| Kiln (West Lab) for 3 hours | Refused: Kiln can be booked for 2 hours at most |
| Ada books Boreal for the whole Wednesday, 07:00–21:30, then Dune that day 10:00–11:00 | The whole day is booked; the extra hour is refused, because one person can hold at most one whole day (14½ hours) |

**Try:**
- The time lists only offer quarter hours. A tester's question: what does the API do with 13:05? (It answers 400,
  "start and end must be on 15-minute boundaries". The UI never sends it.)
- Double-click **Confirm booking**, or send the same request twice through the API with the same `requestKey`:
  you still get one booking.

## 4. Ada's own pages

![My bookings](docs/tour/04-my-bookings.png)

**My bookings** lists what Ada organizes or attends. Rows Ada organized have **Change** and **Cancel**. Check-in isn't
open yet, so each row says when it opens ("Check-in from 09:20" for the 09:30 pairing session). "1:1 with manager" is
**private**: other people see only that Boreal is busy, not the title.

**Day view** and **Week view** show one building's or one room's schedule. **Floor view** shows the building as 3D
floors, coloured free, booked or not bookable for the time you pick:

![Floor view, Harbour HQ, Tuesday 09:30 to 10:30](docs/tour/05-floor-view.png)

Tick **Flat view (no 3D)** for a 2D plan. Narrow screens and "reduce motion" settings get the flat view
automatically. Each room tile is a button with a full description for screen readers.

**Help and support** is where anyone signed in writes to the facility team. Ada already has an answered request:

![Help and support](docs/tour/06-help-and-support.png)

**Try:** open "Can Cy book for me?" and read Fran's answer, then write a new request. **Report a problem** on a
booking row opens the same form with the booking filled in.

## 5. Booking for someone else (as Cy)

Sign out and sign in as `cy`. Cy is Ada's assistant, so the booking dialog has an **Organizer** list with Ada in it.

Book the **Aurora boardroom** (North Office) on Tuesday 14:00–15:00 for 10 people, with Ada as organizer. Two things
happen:
- The booking is **waiting for approval**: the boardroom always needs a facility admin's yes.
- It belongs to **Ada**: it appears in Ada's bookings, and Cy only made it.

**Try:** as Ada, try to book the boardroom yourself. It's refused: only assistants and admins may book it.

## 6. Running the place (as Fran)

Sign in as `fran`. The menu grows: All bookings, Approvals, Admin, Reports, Audit log and Support inbox.

**Approvals** has the demo's boardroom booking for Wednesday (and Cy's, if you did stop 5):

![Approvals](docs/tour/08-approvals.png)

**All bookings** shows everyone's bookings with filters. Cancelled, released and rejected bookings are **hidden by
default**; nothing is ever deleted, and **Show removed** brings them back:

![All bookings](docs/tour/07-all-bookings.png)

**Support inbox** shows requests waiting for the team. Bo's projector problem is open; Ada's question is answered.
Closed requests are hidden until you tick **Show closed requests**:

![Support inbox](docs/tour/09-support-inbox.png)

**Try:**
- Approve the boardroom booking, then cancel one of Ada's bookings (as Ada) and find it again with **Show removed**.
- Reply to Bo's request, then sign in as `bo` and see the answer and the notification.
- Sign in as `ada` and open Bo's request by its address, `#/help?id=SR-DEMO1`: Ada gets "not found", not "forbidden",
  so she can't even tell that the request exists.
- In **Admin → Closures**, close a building for a day that has bookings. They are cancelled and their organizers
  are told why (the app asks you to confirm first).
- In **Admin → Floors**, try to remove the floor Ember is on. It is refused, and the message names the rooms to move first.
- In **Admin → Waitlist**, put Bo on the list for a booked slot, then cancel that booking: Bo gets the offer.
- In **Audit log**, choose an **Event type**, such as *Buildings and rooms*: only that kind is left, also in the CSV.
  Open **Show** on any row: who did it, signed in how, in which request, and what changed.
- **Reports**: room use, no-shows and room-size fit, each downloadable as CSV.

## 7. Watching the record (as Aud)

Sign in as `aud`. The auditor sees all bookings, approvals, reports and the audit log, but has no buttons that change
anything, and the API refuses Aud's writes too. Admin and the support inbox are for facility admins only.

![Audit log](docs/tour/10-audit-log.png)

The **Audit log** records every change: who, what and when, with people's names, and can be downloaded as CSV. Every
entry belongs to one kind of event (bookings, sign-in and keys, booking rules, ...), which is the first filter. For
support requests it records the topic and status, never the text of the messages. (In the picture, Fran approved the boardroom booking and answered Bo, and Ada
cancelled her 1:1. The TEST_SESSION rows are the screenshot script signing in through the test API.)

## 8. Moving the clock

The clock is frozen, so time only moves when you say. Open http://127.0.0.1:8765/docs, the API's own page, and find
the **test support** section. Use **POST /api/v1/test/clock** with `{"now": "2027-01-05T09:25"}`: it's now Tuesday,
five minutes before Ada's pairing session.

1. Back in the app you are signed out: a day has passed in app time, and sessions end after 8 idle hours. Sign in
   as Ada again and open **My bookings**. The Atlas row now has **Check in** (check-in opens 10 minutes before the
   start). Check in.
2. Set the clock to `{"now": "2027-01-05T09:50"}`, then run **POST /api/v1/test/jobs/release-no-shows/run**.
3. As Fran, open **All bookings** for Tuesday with **Show removed**. Two bookings were **released**, because nobody
   checked in within 15 minutes of the start: Cedar's sprint review (09:00 Berlin) and Fjord's North team planning
   (10:00 Helsinki, which is also 09:00 Berlin). Ada's pairing session is still there: she checked in.

**Try:** the other jobs in the same section send reminders, expire waitlist offers and reject approvals nobody
decided. The notifications they send can be read with **GET /api/v1/test/outbox**.

## 9. Behind the scenes

- **The API**: everything the pages do goes through `/api/v1/`, documented at `/docs`. Every error has a fixed
  message, a code and a `requestId`, and never repeats what you sent.
- **German**: switch the language at the top right; the whole interface is translated.
- **Keyboard**: everything works without a mouse, and focus is always visible.
- **WebMCP tools for AI agents**: after sign-in, the page offers tools such as `search_rooms` and `book_room` to a
  browser agent. No browser ships WebMCP by default yet; the browser tests stand in for one
  (see [README.md](README.md#browser-tests-e2e)). Cancelling through an agent always asks the person first.

## Which pages each role sees

| Page | Address | Ada, Bo (employee) | Cy (assistant) | Fran (admin) | Aud (auditor) |
| --- | --- | :-: | :-: | :-: | :-: |
| Find a room | `#/find` | ✔ | ✔ | ✔ | ✔ (no booking) |
| Day view, Week view, Floor view | `#/schedule`, `#/week`, `#/floors` | ✔ | ✔ | ✔ | ✔ |
| My bookings | `#/bookings` | ✔ | ✔ | ✔ | ✔ |
| Waitlist | `#/waitlist` | ✔ | ✔ | ✔ | |
| All bookings, Approvals, Reports, Audit log | `#/all`, `#/approvals`, `#/reports`, `#/audit` | | | ✔ | ✔ (read only) |
| Admin (floors, rooms, closures, waitlist, users, configuration) | `#/admin` | | | ✔ | |
| Support inbox | `#/support` | | | ✔ | |
| Help and support, Workshop seats, Settings | `#/help`, `#/workshops`, `#/settings` | ✔ | ✔ | ✔ | ✔ |

Fran can give Ada, Bo or Cy single permissions (Admin → Users → Change → May manage); each then also sees the page for it.

The pages and their requirements are listed in [REQUIREMENTS.md](REQUIREMENTS.md) (VIEW-01 to VIEW-16). Next: how to
automate all this, in [TESTING-GUIDE.md](TESTING-GUIDE.md).
