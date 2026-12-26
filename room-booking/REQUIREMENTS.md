# Room Booking — Product Requirements

Document version 1.1 · 19 December 2026 · Status as of app version 3.0 · `room-booking/`

This is the requirements baseline for the Room Booking demo app. It describes what a
production-grade office room booking product needs, so the app can serve as a realistic
**system under test** for test automation. Every requirement has an ID, a priority, a
status and testable acceptance criteria, so tests can be traced back to it.

All data is fictional. The product never handles real people, real email or payments.

---

## 1. How to read this document

**Priority (MoSCoW):** **M** must, **S** should, **C** could, **W** won't (this release).

**Status:**

| Mark | Meaning |
| --- | --- |
| ✅ | Implemented and verified: by automated tests, or for UI-only items by a recorded manual check |
| 🟡 | Partly implemented: the gap is named in the requirement |
| ⬜ | Planned, not implemented |

**Requirement IDs** are stable. Rules already implemented keep their `BR-xx` IDs from the
README. New areas use a prefix: `VIEW`, `SEC`, `AUTH`, `ROOM`, `SRCH`, `BR`, `REC`, `CHK`, `CAL`, `NOTIF`,
`CLOS`, `AUD`, `RPT`, `WS`, `API`, `TEST`, and `NFR` for non-functional requirements.

**Acceptance criteria** are written as Given / When / Then, or as checkable bullets.
"Now" means the application clock, which tests can freeze with `APP_NOW`.

---

## 2. Product context

### 2.1 Problem

Employees in a three-building office need to find and book meeting rooms. Today rooms are
double-booked, held by meetings nobody attends, and impossible to plan around holidays or
maintenance. Facility managers cannot tell which rooms are under-used.

### 2.2 Goals and success measures

| Goal | Measure |
| --- | --- |
| No double bookings | 0 overlapping active bookings in the same room, under any load |
| Rooms are not wasted | Bookings without check-in are released within 15 minutes of their start |
| Booking is fast | A user books a matching room in under 60 seconds and 5 interactions |
| Facilities can plan | Weekly utilization per room is available as a report and CSV |

### 2.3 Out of scope

Real calendar integration (Outlook, Google), real email or SMS delivery, catering, visitor
management, payments, hot-desk booking, native mobile apps, single sign-on with a real
identity provider.

### 2.4 Users and roles

| Role | Who | Can |
| --- | --- | --- |
| **Employee** | Anyone with an account | Search rooms; create, change, cancel and check in to **own** bookings; view others' bookings as busy blocks (title hidden if private) |
| **Assistant** | Employee with delegation | Everything an employee can, also on behalf of the people who delegated to them |
| **Facility admin** | Facilities team | Everything; manage buildings, rooms, closures and maintenance; cancel any booking; approve bookings; see reports and the audit log |
| **Auditor** | Compliance, read-only | Read all bookings, reports and the audit log; change nothing |
| **System** | Scheduled jobs | Release no-shows, send reminders, apply closures |

Seeded demo users (fictional, documented passwords for test use only): `ada` (employee),
`bo` (employee), `cy` (assistant for `ada`), `fran` (facility admin), `aud` (auditor).

### 2.5 Pages by audience — VIEW

Two audiences use the product. **Attendees** (employees and assistants) book rooms and manage what is theirs.
**Facilitators** (facility admins, and auditors read-only) see everyone's bookings and run the office. Hiding a page is
a convenience; the server refuses every call a role may not make (SEC-API5), so a hidden page is never the only protection.

| Page (route) | Attendee (employee, assistant) | Facility admin | Auditor | Purpose |
| --- | --- | --- | --- | --- |
| Sign in (`#/`) | ✔ | ✔ | ✔ | AUTH-01 |
| Find a room (`#/find`) | ✔ | ✔ | ✔ (no Book buttons) | SRCH-01..07, booking dialog, join waitlist |
| Day view (`#/schedule`) | ✔ (others' private bookings shown as "Private") | ✔ | ✔ | CAL-01/02 |
| Week view (`#/week`) | ✔ | ✔ | ✔ | CAL-03 |
| My bookings (`#/bookings`) | ✔ own, delegators' and invited | ✔ own | ✔ own (none) | CAL-04/06, change, cancel, check-in, ICS |
| Waitlist (`#/waitlist`) | ✔ own entries | ✔ own entries | — | BR-22 |
| Notifications (`#/notifications`) | ✔ own | ✔ own | ✔ own | NOTIF-03 |
| Settings (`#/settings`) | ✔ | ✔ | ✔ | NOTIF-04, AUTH-05, CAL-05, password |
| Workshop seats (`#/workshops`) | ✔ | ✔ | ✔ | WS-01 |
| Help and support (`#/help`) | ✔ own requests | ✔ own requests | ✔ own requests | SUP-01..04: write to the facility team, follow the replies |
| **All bookings** (`#/all`) | — | ✔ change and cancel any | ✔ read-only | everyone's bookings, filtered by building, dates, organizer, status; removed bookings hidden unless asked |
| **Approvals** (`#/approvals`) | — | ✔ approve, reject | ✔ read-only | BR-18 |
| **Admin** (`#/admin`) | — | ✔ | — | rooms and policies, maintenance, closures, users and delegation (ROOM, CLOS, AUTH-06) |
| **Reports** (`#/reports`) | — | ✔ | ✔ | RPT-01..04 |
| **Audit log** (`#/audit`) | — | ✔ | ✔ | AUD-03 |
| **Support inbox** (`#/support`) | — | ✔ reply, close | — | SUP-05..08: every request, filtered by status and topic; closed ones hidden unless asked |

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| VIEW-01 | The menu shows exactly the pages of the signed-in role in the table above; a route typed by hand that the role may not use falls back to Find a room. | M | ✅ (`e2e/tests/roles.spec.ts`: the menu of all five users against the table above, and every page a role may not open) |
| VIEW-02 | Attendee pages show only actions the user may take: Change and Cancel on own and delegators' bookings, Check in also for invited bookings, no Book buttons for auditors. | M | ✅ (`e2e/tests/roles.spec.ts`; the server-side refusals are tested under SEC-API1 and SEC-API5) |
| VIEW-03 | Facilitators have an All bookings page with filters and paging; auditors see it without any action buttons. | M | ✅ (`e2e/tests/roles.spec.ts`, `e2e/tests/facilitator-pages.spec.ts`) |
| VIEW-03a | Removed bookings (cancelled, released, rejected) are kept (soft delete) and hidden on All bookings by default. A note says how many are hidden; "Show removed" (`data-testid=all-show-removed`, kept in the address as `removed=shown`) shows them. Choosing a status shows exactly that status. | M | ✅ (browser-automated: `e2e/tests/removed-filter.spec.ts`, 7 tests, every removed status made through the API) |
| VIEW-08 | Floor view (`#/floors`): a building's floors stacked in CSS 3D, each room a tile coloured free, booked or not bookable for a chosen slot; a free tile opens the booking dialog. Tiles are buttons with full labels (`data-testid=floor-room`, `data-status`). "Flat view", screens under 640 px and reduced motion show the same buttons without 3D or animation. No library, no canvas. | S | ✅ (browser-automated: `e2e/tests/floors.spec.ts`, 10 tests. Its reduced-motion test found that reduced motion kept the 3D transform; fixed 2026-12-20) |
| VIEW-04 | Every page an attendee can open works for a user who has never been given extra rights; nothing on it calls an admin-only endpoint. | M | ✅ (`e2e/tests/roles.spec.ts`: every page of every role, no refused call) |
| VIEW-09 | The menu never hides pages: at 1024 px and wider every item is visible without scrolling sideways (it wraps to a second line when needed). | S | ✅ (`e2e/tests/explore-fixes.spec.ts`; finding E-06) |
| VIEW-10 | Every date-time shown to people (notifications, audit log, tokens, support messages) is in office time, the same as the header clock, whatever the browser's own time zone. | M | ✅ (`e2e/tests/explore-fixes.spec.ts` with the browser in Tokyo time; finding E-02) |
| VIEW-11 | Signing out reloads the page, so nothing of the previous user (drafts, lists, the colleague directory) stays in memory or in the page. | M | ✅ (`e2e/tests/explore-fixes.spec.ts`; finding E-05) |
| VIEW-12 | Find a room opens at the next free quarter hour when the date is today, so the first result is bookable rather than "In the past". | S | ✅ (`e2e/tests/explore-fixes.spec.ts`; finding E-01) |
| VIEW-13 | Check in is offered only while check-in is open (CHK-01); before that, the booking shows when it opens. The API reports `checkInOpen` and `checkInOpensAt` on each booking. | S | ✅ (pytest `test_chk_window_fields`, `e2e/tests/explore-fixes.spec.ts`; finding E-04) |
| VIEW-14 | The audit log shows people by name, with the user ID kept in a tooltip. | C | ✅ (`e2e/tests/explore-fixes.spec.ts`; finding E-07) |
| VIEW-15 | Every date field shows and accepts DD/MM/YYYY, whatever the browser's language, with the format in its label (German: TT/MM/JJJJ). While typing, only digits and `/` are kept and the slashes are filled in. A date in any other shape, a day that does not exist, or one before the first allowed day is refused on the page with a clear message, before any request. The API and the WebMCP tools still use ISO dates (YYYY-MM-DD). | S | ✅ (`e2e/tests/dates.spec.ts`, `features/dates.feature`; finding E-15) |

---

## 3. Functional requirements

### 3.1 Accounts and access — AUTH

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| AUTH-01 | Users sign in with username and password and sign out. A session lasts 8 hours of inactivity at most. | M | ✅ |
| AUTH-02 | Every API call except `/health`, `/config`, sign-in and the UI's static files requires a signed-in session or a personal API token. | M | ✅ |
| AUTH-03 | Permissions follow the role table in 2.4 and the matrix below. | M | ✅ |
| AUTH-04 | After 5 failed sign-ins in 15 minutes, the account is locked for 15 minutes. The response does not reveal whether the username exists. | S | ✅ |
| AUTH-05 | Users can create and revoke personal API tokens for scripts and API tests. A token is shown once and stored only as a hash. | S | ✅ |
| AUTH-06 | A facility admin can create, deactivate and reactivate accounts and set their role. A deactivated user cannot sign in; their future bookings are cancelled with notification. | S | ✅ |

**Permission matrix**

| Action | Employee | Assistant | Facility admin | Auditor |
| --- | --- | --- | --- | --- |
| Search rooms, see schedules | ✔ | ✔ | ✔ | ✔ |
| Create a booking for self | ✔ | ✔ | ✔ | ✘ |
| Create a booking for someone else | ✘ | for delegators | ✔ | ✘ |
| Change or cancel a booking | own | own + delegators' | any | ✘ |
| See title of a private booking | own, or invited as attendee | own + delegators' | ✔ | ✔ |
| Manage rooms, closures, users | ✘ | ✘ | ✔ | ✘ |
| Approve bookings | ✘ | ✘ | ✔ | ✘ |
| Reports, audit log | ✘ | ✘ | ✔ | ✔ |

**Acceptance criteria**

- AUTH-02: Given no session, when `GET /bookings` is called, then the response is `401 UNAUTHENTICATED` and the UI redirects to the sign-in page.
- AUTH-03: Given `bo` is signed in, when `bo` cancels a booking owned by `ada`, then the response is `403 FORBIDDEN` and the booking is unchanged. The same request by `cy` (assistant for `ada`) or `fran` succeeds.
- AUTH-03: Given a private booking by `ada`, when `bo` views the schedule, then the block shows "Private" and no title; the API omits `title` and `attendees`.
- AUTH-04: Given 5 wrong passwords for `ada` within 15 minutes, when the correct password is sent, then sign-in fails with `423 ACCOUNT_LOCKED`; after 15 minutes of application time it succeeds.

### 3.2 Buildings and rooms — ROOM

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| ROOM-01 | The system holds rooms with ID, name, floor (a whole number), capacity and equipment. | M | ✅ |
| ROOM-02 | Rooms belong to a building. A building has a name, address and IANA time zone, and its own opening hours per weekday. | S | ✅ |
| ROOM-03 | Rooms have accessibility attributes: step-free access, hearing loop, height-adjustable table. Search can filter on them. | S | ✅ |
| ROOM-04 | A facility admin can create and edit rooms. Lowering capacity below the attendee count of existing future bookings is allowed only after a warning listing those bookings. | S | ✅ |
| ROOM-05 | A facility admin can deactivate a room. A deactivated room is not offered in search; its future bookings are cancelled with notification and an audit entry. Deactivation can be undone; cancelled bookings stay cancelled. | S | ✅ |
| ROOM-06 | A facility admin can block a room for maintenance for a time range. The block behaves like a booking for overlap purposes, is shown as "Maintenance", and existing overlapping bookings are listed for the admin to cancel or keep. | S | ✅ |
| ROOM-07 | Rooms can carry booking policies that override the defaults: maximum duration (15 minutes to 8 hours), requires approval, restricted to roles. A refusal for length states the limit that applies. | C | ✅ |
| ROOM-08 | Seeded rooms (Atlas, Boreal, Cedar, Dune, Ember) keep their IDs, capacities and equipment in every version, so existing tests keep working. | M | ✅ |

**Acceptance criteria**

- ROOM-05: Given Cedar has 2 future active bookings, when `fran` deactivates Cedar, then both bookings become `cancelled` with reason `ROOM_DEACTIVATED`, each organizer gets a notification, and Cedar no longer appears in `GET /rooms` unless `includeInactive=true` is passed by an admin.
- ROOM-06: Given a maintenance block on Boreal Tuesday 12:00–14:00, when anyone books Boreal 13:00–13:30, then the response is `409 BOOKING_CONFLICT` with `conflictType: "maintenance"`.

### 3.3 Search and availability — SRCH

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| SRCH-01 | Search rooms by minimum capacity and required equipment (all must match). | M | ✅ |
| SRCH-02 | With a date and time window, every room shows whether it is free; "only available" hides busy rooms. | M | ✅ |
| SRCH-03 | A room's day schedule lists active bookings and the free gaps within opening hours. | M | ✅ |
| SRCH-04 | When no room matches, the system suggests up to 3 alternatives: the same room at the nearest free slot of the same length that day, and other rooms that are free at that time but lack one requested feature. | S | ✅ |
| SRCH-05 | Results are sorted by best fit: smallest room that fits first, then floor, then name. | S | ✅ |
| SRCH-06 | Search can filter by building, floor and accessibility attributes. | S | ✅ |
| SRCH-07 | "Find a time": given a set of rooms or a minimum capacity, a date range and a duration, list the first 10 free slots. | C | ✅ |

**Acceptance criteria**

- SRCH-04: Given Boreal is booked 10:00–11:00 and Cedar and Ember are booked 10:00–11:00, when a user searches 10:00–11:00 for 8 people with a whiteboard, then the response has no available room and `suggestions` contains Boreal 11:00–12:00.
- SRCH-05: When searching for 3 people with no equipment filter, Atlas (4) is listed before Boreal (8), Cedar (12) and Ember (20); Dune (2) is excluded.

### 3.4 Booking rules — BR

Rules BR-01 to BR-13 are implemented. The tests in [tests/test_bookings.py](tests/test_bookings.py) name the rule
and the error code each one expects; summary:

| ID | Rule | Pri | Status |
| --- | --- | --- | --- |
| BR-01 | Room must exist | M | ✅ |
| BR-02 | Title required, trimmed, at most 80 characters | M | ✅ |
| BR-03 | Organizer alias required, trimmed, at most 40 characters | M | ✅ (since v3 the alias is the user's display name, BR-14, so the rule applies where an admin sets that name) |
| BR-04 | Attendee count from 1 to room capacity | M | ✅ |
| BR-05 | Date and 15-minute time formats | M | ✅ |
| BR-06 | Start before end; at most 4 hours | M | ✅ |
| BR-07 | Within opening hours | M | ✅ |
| BR-08 | Weekdays only | M | ✅ (becomes "building open days" with CLOS-01) |
| BR-09 | Starts in the future; at most 60 days ahead | M | ✅ |
| BR-10 | No overlap in the same room; back-to-back allowed | M | ✅ |
| BR-11 | Idempotent create by request key | M | ✅ |
| BR-12 | Cancel frees the slot; repeat is harmless; started bookings cannot be cancelled | M | ✅ |
| BR-13 | Reschedule re-checks all rules; cancelled or started bookings cannot change | M | ✅ |

New rules:

| ID | Rule | Pri | Status |
| --- | --- | --- | --- |
| BR-14 | The organizer is the signed-in user (or, for assistants and admins, a chosen user). `organizerAlias` is replaced by `organizerId`; the alias remains a read-only display name. | M | ✅ |
| BR-15 | **Quota:** an employee can hold at most 10 active future bookings and at most 4 hours of bookings per day. Admin bookings are exempt. | S | ✅ |
| BR-16 | **Attendees:** a booking can list up to 50 attendees by user ID. `attendeeCount` must be at least the number of listed attendees + 1 (organizer). Attendees are notified. | S | ✅ |
| BR-17 | **Private bookings:** an organizer can mark a booking private (see AUTH-03). | S | ✅ |
| BR-18 | **Approval:** bookings in rooms with the "requires approval" policy, or for more than 12 people, start as `pending`. A pending booking holds the slot. A facility admin approves (→ `active`) or rejects with a reason (→ `rejected`, slot freed). Pending bookings not decided 24 hours before start are rejected automatically. | S | ✅ |
| BR-19 | **Optimistic concurrency:** every booking has a `version`. `PATCH` and `cancel` accept `If-Match`; a stale version returns `412 PRECONDITION_FAILED` and changes nothing. | S | ✅ |
| BR-20 | **Cleaning buffer:** rooms may define a buffer (default 0, Ember 15 minutes) that must stay free after each booking. | C | ✅ |
| BR-21 | **Cancellation reason:** cancelling accepts an optional reason (max 200 characters), stored and shown in history. System cancellations use fixed reasons: `NO_SHOW`, `ROOM_DEACTIVATED`, `CLOSURE`, `USER_DEACTIVATED`, `APPROVAL_REJECTED`, `MAINTENANCE`. User cancellations store `USER_CANCELLED` plus the optional text. | S | ✅ |
| BR-22 | **Waitlist:** a user can join the waitlist for a busy room and slot. When the slot frees, the first person in line is notified and has 30 minutes to claim it before the next person is offered it. The offer is a head start, not a hold: others can still book the slot directly. | C | ✅ |
| BR-23 | **Booking status model:** `pending` → `active` → (`checked_in` \| `cancelled` \| `released`); `pending` → `rejected`. No other transitions are allowed. Only `pending`, `active` and `checked_in` block a slot. | M | ✅ |

**Acceptance criteria (new rules)**

- BR-15: Given `ada` has bookings totalling 3h30 on Tuesday, when `ada` books another 45 minutes that day, then the response is `422 DAILY_QUOTA_EXCEEDED` and nothing is created. A 30-minute booking succeeds.
- BR-15: Given `ada` holds 10 active future bookings, when `ada` creates an 11th, then `422 BOOKING_LIMIT_REACHED`. After cancelling one, the create succeeds.
- BR-18: Given a 14-person booking in Ember, then it is created with status `pending` and the slot is blocked for others. When `fran` rejects it with reason "Room reserved for training", the organizer is notified, the status is `rejected`, and the slot is free.
- BR-19: Given two browser tabs show the same booking at version 3, when tab A saves a new time (version becomes 4) and tab B then saves, tab B gets `412 PRECONDITION_FAILED` and the UI says the booking was changed elsewhere and reloads it.
- BR-23: Every attempt at a transition not in the model returns `409 INVALID_STATUS_TRANSITION`.

### 3.5 Recurring bookings — REC

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| REC-01 | A booking can repeat daily (weekdays) or weekly on chosen weekdays, ending on a date or after N occurrences (max 52), within the booking horizon. | S | ✅ |
| REC-02 | Creating a series checks every occurrence. The user chooses: **all or nothing** (reject if any occurrence conflicts) or **skip conflicts** (create the free ones and report the skipped dates). | S | ✅ |
| REC-03 | A user can change or cancel one occurrence, this and following occurrences, or the whole series. Past occurrences are never changed. | S | ✅ |
| REC-04 | Each occurrence is a normal booking with a `seriesId`, so all booking rules apply to it individually. | S | ✅ |

**Acceptance criteria**

- REC-02: Given Atlas is booked on Wednesday 13 January 10:00–11:00, when `ada` creates a weekly series Mondays and Wednesdays 10:00–11:00 for 4 weeks in "skip conflicts" mode, then 7 occurrences are created and the response lists 13 January as skipped with `BOOKING_CONFLICT`. In "all or nothing" mode, nothing is created.
- REC-03: Cancelling "this and following" on the 3rd of 8 occurrences cancels occurrences 3–8 and leaves 1–2 active.

### 3.6 Check-in and no-shows — CHK

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| CHK-01 | The organizer or an attendee can check in from 10 minutes before start until 15 minutes after start. Status becomes `checked_in`. | S | ✅ |
| CHK-02 | A booking not checked in 15 minutes after start is released automatically: status `released`, reason `NO_SHOW`, the remaining time becomes free, the organizer is notified. | S | ✅ |
| CHK-03 | A user can end a checked-in meeting early; the rest of the slot becomes free. | C | ✅ |
| CHK-04 | Rooms can opt out of check-in (for example the Dune phone booth). | C | ✅ |

**Acceptance criteria**

- CHK-01: Given a booking 10:00–11:00, check-in at 09:49 returns `422 CHECK_IN_NOT_OPEN`; at 09:50 and at 10:15 it succeeds; at 10:16 it returns `422 CHECK_IN_CLOSED`.
- CHK-02: Given the same booking was not checked in, when the clock reaches 10:15 and the release job runs, then the booking is `released` and the room shows free 10:15–11:00. The job is idempotent: running it twice releases once.

### 3.7 Calendar views — CAL

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| CAL-01 | Day view of all rooms on a timeline, with previous/next day navigation. | M | ✅ |
| CAL-02 | Clicking or pressing Enter on a free area of the day view opens the booking dialog for that room and the nearest 30-minute slot. | S | ✅ |
| CAL-03 | Week view for one room. | S | ✅ |
| CAL-04 | "My bookings": upcoming and past bookings of the signed-in user, including those where they are an attendee. A booking is past once its end has passed in its building's time zone, or it was released. | M | ✅ |
| CAL-05 | Each booking offers an `.ics` download; each user has a private iCalendar feed URL of their bookings that they can regenerate. | C | ✅ |
| CAL-06 | A booking's history shows every change (from AUD-01) to users allowed to see the booking. | S | ✅ |

### 3.8 Notifications — NOTIF

Notifications are written to an internal outbox. Nothing is ever sent outside the system.

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| NOTIF-01 | Organizer and attendees receive a notification when a booking is created, changed, cancelled, approved, rejected or released. | S | ✅ |
| NOTIF-02 | A reminder goes to the organizer 15 minutes before start, with a check-in link. | C | ✅ |
| NOTIF-03 | Users see their notifications in an in-app inbox with unread count, and can mark them read. | S | ✅ |
| NOTIF-04 | Users can turn off each notification type except approval decisions and system cancellations. | C | ✅ |
| NOTIF-05 | Each notification has type, recipient, booking ID, subject, body and created time, and is readable through the test API (TEST-05). | S | ✅ |
| NOTIF-06 | A notification about a booking links to it in the app (My bookings, opening that booking); the body holds no raw paths or IDs a person would have to copy. A waitlist offer links to the waitlist, where it is claimed. | S | ✅ (pytest `test_notif02_notif06_reminder_15_minutes_before_without_a_raw_path`, `e2e/tests/explore-fixes.spec.ts`, `e2e/tests/attendee-pages.spec.ts`; findings E-03, E-27, E-28, E-29) |

**Acceptance criteria**

- NOTIF-01: Given a booking by `ada` with attendee `bo`, when `ada` moves it to 14:00, then exactly one `BOOKING_CHANGED` notification each is created for `ada` and `bo`, naming the old and new times.

### 3.9 Closures and holidays — CLOS

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| CLOS-01 | A facility admin manages closures per building: public holidays (whole day) and partial closures (time range). Weekends are closed by default per building opening hours. | S | ✅ |
| CLOS-02 | Booking during a closure returns `422 BUILDING_CLOSED` with the closure name. | S | ✅ |
| CLOS-03 | Adding a closure over existing bookings lists them; on confirmation they are cancelled with reason `CLOSURE` and organizers are notified. | S | ✅ |
| CLOS-04 | Seed data contains the fictional public holidays of the demo country for the current and next year. | C | ✅ (counted from the app's clock, in office time, when the data is loaded with `--reset`; data kept longer than that needs a new load) |

### 3.10 Audit log — AUD

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| AUD-01 | Every change to bookings, rooms, closures, users, roles and API tokens (never the token itself) writes an audit entry: time, actor (user or `system`), action, entity, entity ID, before and after values. | S | ✅ |
| AUD-02 | Audit entries cannot be changed or deleted through any API. Only a fixture reset (test environments) clears them. | S | ✅ |
| AUD-03 | Facility admins and auditors can filter the audit log by date range, actor, entity and action, and export it as CSV. | S | ✅ |
| AUD-04 | Rejected requests (4xx) do not create audit entries; sign-in failures do. | S | ✅ |

### 3.11 Reports — RPT

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| RPT-01 | Utilization per room for a date range: booked hours ÷ open hours, and checked-in hours ÷ open hours. | S | ✅ |
| RPT-02 | No-show rate per room and per organizer. | C | ✅ |
| RPT-03 | Right-sizing: share of bookings where `attendeeCount` is below half the room capacity. | C | ✅ |
| RPT-04 | Every report can be exported as CSV with the same numbers as on screen. | S | ✅ |

**Acceptance criteria**

- RPT-01: Given Atlas is open 13 hours a day and has 6.5 booked hours on Monday and none on Tuesday, the report for Monday–Tuesday shows Atlas at 25.0 % booked utilization. Cancelled, rejected and released time does not count as booked; released time before release does.

### 3.12 Workshop seat desk — WS

The original hackathon feature, kept for compatibility with the kit's verifier.

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| WS-01 | AC-01 to AC-08 of the [hackathon PRD](../docs/01-Starter-PRD.md) (rules version 1.1) hold. | M | ✅ (AC-01 UI checked by hand) |
| WS-02 | `tools/verify.py` passes against `adapter.json` with 10 race batches. | M | ✅ |
| WS-03 | When AUTH is introduced, the workshop endpoints stay reachable without sign-in when `WORKSHOP_OPEN_API=1` (default in tests), so the verifier keeps working. | M | ✅ |

### 3.13 Agent tools (WebMCP) — AGENT

The page registers its actions as [WebMCP](https://webmachinelearning.github.io/webmcp/) tools (`navigator.modelContext` or `document.modelContext`, W3C community draft, origin trial in Chrome and Edge as of December 2026). An agent in the browser, or a test that provides `modelContext`, can call them.

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| AGENT-01 | After sign-in the page registers the role's tools: `search_rooms`, `list_my_bookings`, `open_floor_view` for everyone; `book_room` and `cancel_booking` for roles that may write; `show_removed_bookings` for facilitators. Sign-out unregisters them (abort signal). Without WebMCP nothing is registered and the app works the same. Settings says which applies. | S | ✅ (browser-automated: `e2e/tests/webmcp-tools.spec.ts`, tool sets per role and withdrawal on sign-out) |
| AGENT-02 | Tools act as the signed-in user through the same API as the page, so every server rule applies: a second `book_room` with the same `requestKey` returns the first booking (`replay: true`); an overlapping one returns `BOOKING_CONFLICT`. | M | ✅ (browser-automated: `e2e/tests/webmcp-server.spec.ts`, server rules, replay, conflicts, permissions, sessions) |
| AGENT-03 | Arguments are validated against each tool's `inputSchema` in the page (the browser does not), and a bad call returns `isError` with `INVALID_ARGUMENTS` and every problem listed. | M | ✅ (browser-automated: `e2e/tests/webmcp-tools.spec.ts`, no request is sent for bad arguments) |
| AGENT-04 | `cancel_booking` asks the person first (the agent's `requestUserInteraction` when offered, else the page's confirm dialog); declining changes nothing. Cancelled bookings stay on record; `list_my_bookings` leaves them out unless `includeRemoved` is true. | M | ✅ (browser-automated: `e2e/tests/webmcp-server.spec.ts`, confirm, decline by Close and Escape, stale version. Earlier hand check found the dialog-close defect) |
| AGENT-05 | Results use the MCP content shape (`content: [{type: 'text', text: <JSON>}]`); errors carry the API's error code. | S | ✅ (browser-automated: result shape and error codes in both WebMCP spec files) |

---

### 3.14 Help and support messages — SUP

Any signed-in person can write to the facility team (a broken screen, a booking that went wrong, a question about
access) and follow the answer in the app. Facility admins work through the requests in a support inbox. Messages are
plain text, kept for good (closing is a status, not a delete) and seen only by the person who wrote and by facility
admins. Nothing leaves the system: replies arrive as in-app notifications.

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| SUP-01 | A signed-in user (any role) creates a request with a topic (`BOOKING`, `ROOM`, `ACCOUNT`, `OTHER`), a subject (1–120 characters) and a message (1–4 000 characters), optionally about one booking or one room they can see, and a `requestKey`. Repeating the same `requestKey` returns the first request (200); the same key with different content is `409 IDEMPOTENCY_KEY_REUSED`. | M | ✅ |
| SUP-02 | The user sees their own requests, newest activity first, each with its status (`open`, `answered`, `closed`) and the full conversation. Someone else's request answers `404 SUPPORT_REQUEST_NOT_FOUND`, exactly like a missing one (API-09). | M | ✅ |
| SUP-03 | The user can add a message to their own `open` or `answered` request (status becomes `open`) and can close it. A closed request takes no more messages: `409 SUPPORT_REQUEST_CLOSED`; the user starts a new one. | M | ✅ |
| SUP-04 | A user can open at most 5 new requests in any hour: the 6th is `429 SUPPORT_LIMIT` with `Retry-After`. Replies are not limited this way (API-06 still applies). | S | ✅ |
| SUP-05 | Facility admins see every request in the support inbox: open and answered by default, oldest waiting first; closed requests only when asked (`includeClosed=true`), as for removed bookings; the page says how many the chosen filter hides. Filters: status, topic. | M | ✅ |
| SUP-06 | An admin reply sets the status to `answered` and notifies the requester (`SUPPORT_REPLY`, cannot be switched off). A new request or a user's follow-up notifies every active admin (`SUPPORT_NEW`). Notifications name the subject only, never the message text. | M | ✅ |
| SUP-07 | An admin can close a request with an optional resolution note (up to 1 000 characters) and reopen a closed one. Messages are never edited or deleted. | S | ✅ |
| SUP-08 | Every create, reply, close and reopen is in the audit log (`SUPPORT_*`) with the request ID, topic and status, but without the subject or message text. Auditors do not see support messages. | M | ✅ |
| SUP-09 | Text is stored and returned exactly as written and shown as text, never as HTML. Unknown fields are `400 UNKNOWN_FIELD`; errors follow API-10 (no caller input repeated). | M | ✅ |
| SUP-10 | Every request has a `version` that rises with each reply, close and reopen. A reply or close sent with `If-Match` and an older version is refused with `412 PRECONDITION_FAILED` (`details: currentVersion`) and stores nothing; the page then shows the new messages and keeps the unsent text. Without `If-Match` the write goes through, as for bookings. | M | ✅ |

Tests: pytest `tests/test_support.py` (one or more per SUP item), browser `e2e/tests/support.spec.ts`, BDD
`e2e/features/support.feature`; six planted defects in `e2e/scripts/negative-controls.mjs`.

**Acceptance criteria**

- SUP-01: Given `ada` is signed in, when `ada` sends topic `ROOM`, room `R-CEDAR`, subject "Projector flickers" and a message, then the response is `201` with status `open`, and `fran` has an unread `SUPPORT_NEW` notification naming the subject.
- SUP-02: Given `ada` has request `SR-1`, when `bo` asks for `SR-1`, then the response is `404 SUPPORT_REQUEST_NOT_FOUND`, the same as for `SR-NOPE`.
- SUP-03: Given `fran` closed `SR-1`, when `ada` adds a message, then the response is `409 SUPPORT_REQUEST_CLOSED` and the conversation is unchanged.
- SUP-05: Given one open, one answered and one closed request, when `fran` opens the inbox, then two are listed, the oldest waiting first; with "Show closed" all three are.
- SUP-06: Given `ada`'s open request, when `fran` replies, then the status is `answered` and `ada` has a `SUPPORT_REPLY` notification even if `ada` switched other notifications off.

## 4. API requirements — API

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| API-01 | JSON over HTTP; every rejection is a 4xx/5xx with `{"error": {"code", "message", "details?"}}`; never a 2xx with an error. Malformed input is a 4xx, never a 500; dates must be between 2000 and 2100. | M | ✅ |
| API-02 | Machine-readable OpenAPI 3 description at `/openapi.json` and interactive docs at `/docs`, matching the implementation. | M | ✅ |
| API-03 | New endpoints live under `/api/v1/`. Existing unversioned paths keep working as aliases until v4. | S | ✅ |
| API-04 | List endpoints are paginated with `limit` (default 50, max 200) and an opaque `cursor`; responses include `nextCursor`. | S | 🟡 (bookings, audit, notifications and users are paged; rooms, buildings, closures and the waitlist return everything, as they stay small) |
| API-05 | Every response carries an `X-Request-Id` (echoed if the client sent one); errors include it in the body. | S | ✅ |
| API-06 | Rate limit: 120 requests per minute per user or token; above that `429 RATE_LIMITED` with `Retry-After`. Disabled when `ENABLE_TEST_API=1`. | C | ✅ |
| API-07 | Timestamps in responses are ISO 8601 with offset; booking `date`, `start`, `end` remain building-local wall-clock values plus the building's `timeZone`. | S | ✅ |
| API-08 | Unknown JSON fields, on create and on `PATCH`, are rejected with `400 UNKNOWN_FIELD`; `details` names each field that looks like a field name (API-10). | C | ✅ (`test_sec_api3_no_mass_assignment`, `test_api08_every_unknown_field_is_the_same_code_with_fixed_text`) |
| API-09 | Not-found versus forbidden. A record the caller may not know exists answers `404` exactly as a missing one does (another user's notification, token or waitlist entry). `403 FORBIDDEN` is used only when the caller can already see the record but may not change it (a colleague's booking, which every schedule shows as busy). A new feature that hides records (for example hidden rooms) must answer `404` for them. | M | ✅ (`test_sec_api1_users_cannot_act_on_other_peoples_objects`) |
| API-10 | Error messages are fixed text and never repeat caller input: no IDs, field names, usernames or values from the request. The `field` detail names a field only when it looks like a field name; an unknown attendee is reported by its position in the list. The request ID is the one exception: it is echoed only when it is 1–64 letters, digits, `-`, `_` or `.`. | M | ✅ (`test_sec_not_found_answers_are_fixed_text_for_every_id_route` and four more `test_sec_*` checks; four planted defects each made a test fail, 2026-12-20) |
| API-11 | Every response is described in the OpenAPI spec: a schema for each success status of each operation, and the Error body for any 4xx/5xx. Objects are closed (no field the schema does not list). The spec is published as `docs/openapi.json` and served at `/openapi.json`. Every response the pytest suite receives is validated against it, and every documented operation must return a success response at least once per run. | S | ✅ (`tests/test_contract.py`, the `api_contract` hook in `tests/conftest.py`, `scripts/contract_coverage.py`; four planted defects each caught, 2026-12-21; finding E-16) |

### 4.1 Security: OWASP compliance — SEC (Must)

Compliance with the **OWASP API Security Top 10 (2023)** and the **OWASP Top 10 (2021)** is a Must. Each item names the
control and the automated test that fails when the control breaks (`tests/test_owasp.py` unless noted). "Not applicable"
is a claim too, so it has a test where one is possible. Last checked 19 December 2026, on Windows 11, Python 3.14.7, in
Chromium for the UI checks; the browser security checks also pass in Firefox and WebKit since 21 December 2026.

| ID | OWASP item | Control in this app | Test | Status |
| --- | --- | --- | --- | --- |
| SEC-API1 | API1 Broken object level authorization | Writes check `acts_for` organizer; notifications, tokens and waitlist entries are scoped to their owner; private titles and attendees removed for others in every list, schedule and week view; random 48-bit IDs | `test_sec_api1_*`, `test_auth03_permission_matrix_on_change_and_cancel`, `test_br17_*` | ✅ |
| SEC-API2 | API2 Broken authentication | PBKDF2-SHA256 600 000; equal-time check for unknown users; lockout after 5 failures; new session on every sign-in; 8 h idle expiry; password change ends other sessions and revokes tokens; tokens stored as SHA-256 | `test_sec_api2_*`, `test_auth01_*`, `test_auth04_*`, `test_auth05_*` | ✅ |
| SEC-API3 | API3 Broken object property level authorization | Unknown fields refused on create; server-owned fields (`id`, `status`, `version`, `organizerId`, `createdBy`) cannot be set or changed; no hash, token or feed secret in any response | `test_sec_api3_*` | ✅ |
| SEC-API4 | API4 Unrestricted resource consumption | 64 KiB body cap (413), chunked bodies refused (411), page size ≤ 200, report ≤ 366 days, find-time ≤ 31 days, series ≤ 52, attendees ≤ 50, 120 requests per minute per user | `test_sec_api4_*`, `test_api06_rate_limit_without_test_api` | ✅ |
| SEC-API5 | API5 Broken function level authorization | Admin functions call `require_admin`, reports and audit `require_reader`, auditors `require_write` fails | `test_sec_api5_admin_functions_refuse_everyone_else`, `test_auth03_admin_only_areas` | ✅ |
| SEC-API6 | API6 Unrestricted access to sensitive business flows | Booking quotas (10 upcoming, 4 h a day), idempotent create, approval above 12 people | `test_sec_api6_booking_flow_cannot_be_hoarded`, `test_br15_*` | ✅ |
| SEC-API7 | API7 Server-side request forgery | The server makes no outbound requests: no HTTP client or socket module is imported | `test_sec_api7_the_server_makes_no_outbound_requests` (static) | ✅ not applicable, enforced |
| SEC-API8 | API8 Security misconfiguration | Host allow-list against DNS rebinding (`ALLOWED_HOSTS`); CSP without inline script or style, `nosniff`, `X-Frame-Options`, `Referrer-Policy`; no CORS headers; no server version; JSON errors without stack traces or repeated caller input (API-10); test API off unless asked and refused off loopback | `test_sec_api8_*`, `test_nfr06_security_headers`, `test_test07_*`; nightly OWASP ZAP scan (`scripts/zap_scan.py`) | ✅ |
| SEC-API9 | API9 Improper inventory management | One versioned API (`/api/v1`), every route in the OpenAPI document; unversioned aliases documented and hidden from the schema | `test_sec_api9_every_route_is_documented_and_versioned` | ✅ |
| SEC-API10 | API10 Unsafe consumption of APIs | No third-party API is consumed; runtime dependencies are exactly FastAPI, uvicorn and tzdata | `test_sec_api10_no_third_party_api_is_consumed` | ✅ not applicable, enforced |
| SEC-A01 | A01 Broken access control | As SEC-API1 and SEC-API5; CSRF token on cookie writes; `SameSite=Lax` cookie | as above, `test_nfr05_csrf_token_required_for_cookie_writes`; browser: CSRF without token and cross-site form post (`e2e/tests/security.spec.ts`) | ✅ |
| SEC-A02 | A02 Cryptographic failures | Slow password hash; token and session hashes; `Secure` cookie behind HTTPS. Plain HTTP on loopback only; a deployment must terminate TLS in front | `test_sec_a02_secrets_are_stored_hashed`, `test_auth01_sign_in_with_cookie_and_sign_out` | 🟡 (no TLS in the app itself, by design; the container must sit behind a TLS proxy, which is not tested) |
| SEC-A03 | A03 Injection | Parameterised SQL only; markup stored literally and escaped in the UI (`esc()`) and in ICS; CSV exports prefix formula characters | `test_sec_a03_*`; UI rendering checked by hand in Chromium (title `<img onerror>` shown as text in My bookings, day view, All bookings); browser: injected inline script, inline handler and foreign script blocked by the CSP, stored room-name markup shown as text (`e2e/tests/security.spec.ts`) | ✅ (UI XSS has a static check and a manual check, no browser-automated test) |
| SEC-A04 | A04 Insecure design | Idempotency keys, optimistic locking (`If-Match`), quotas, approval, append-only audit, privacy by default for private bookings | `test_sec_a04_*`, BR-11/BR-19 tests | ✅ |
| SEC-A05 | A05 Security misconfiguration | As SEC-API8 | as SEC-API8; browser: page headers, framing and inline styles refused (`e2e/tests/security.spec.ts`) | ✅ |
| SEC-A06 | A06 Vulnerable and outdated components | Every dependency pinned; `pip-audit` run (19 Dec 2026: no known vulnerabilities) and in CI; Dependabot for pip and GitHub Actions | `test_sec_a06_runtime_dependencies_are_pinned`, CI job `audit` | ✅ |
| SEC-A07 | A07 Identification and authentication failures | As SEC-API2 | as SEC-API2; browser: HttpOnly/SameSite cookie, no token in page storage, copied cookie dead after sign-out (`e2e/tests/security.spec.ts`) | ✅ |
| SEC-A08 | A08 Software and data integrity failures | GitHub Actions pinned by SHA; audit log has no write API; pinned dependencies (no hashes) | `test_sec_a08_audit_log_is_append_only` | 🟡 (requirements are pinned by version, not by hash) |
| SEC-A09 | A09 Security logging and monitoring failures | JSON request log with request and user ID; sign-in failures in the audit log; no passwords, tokens or feed URLs logged | `test_sec_a09_security_events_are_logged_without_secrets`, `test_aud04_*` | 🟡 (no alerting: nothing watches the log) |
| SEC-A10 | A10 Server-side request forgery | As SEC-API7 | as SEC-API7 | ✅ not applicable, enforced |

**What this does not establish:** no external penetration test or DAST scan has been run; the TLS deployment, alerting
and hash-pinned installs above are open; the browser-side XSS check is manual. Compliance here means "each Top 10 item
has a named control and a test that fails when it breaks", not "free of vulnerabilities".

---

## 5. Testability requirements — TEST

The product exists to be tested, so these are first-class requirements.

| ID | Requirement | Pri | Status |
| --- | --- | --- | --- |
| TEST-01 | The application clock can be frozen (`APP_NOW`) and, with the test API, set and advanced at runtime (`POST /test/clock`). Scheduled jobs (CHK-02, BR-18, NOTIF-02) run on this clock. | M | ✅ |
| TEST-02 | `POST /test/reset` restores a named seed profile: `empty`, `demo`, `busy-week` (80 % of slots booked), `edge-cases` (bookings at opening/closing and horizon boundaries). | M | ✅ |
| TEST-03 | `POST /test/jobs/{name}/run` runs a scheduled job immediately and returns what it changed. | S | ✅ |
| TEST-04 | Every interactive element and result row has a stable `data-testid`; every input has an accessible label. | M | ✅ |
| TEST-05 | `GET /test/outbox` lists notifications (filter by recipient and type); `DELETE /test/outbox` clears it. | S | ✅ |
| TEST-06 | `POST /test/session` signs in as a seeded user and returns a session cookie and API token, so tests skip the sign-in UI. | S | ✅ |
| TEST-07 | Test endpoints exist only when `ENABLE_TEST_API=1`, and the app refuses to start with it if bound to anything other than loopback. | M | ✅ |
| TEST-08 | Each run can use its own `DATA_DIR` and `PORT`, so suites run in parallel without sharing state. | M | ✅ |
| TEST-09 | Optional deterministic IDs (`DETERMINISTIC_IDS=1` → `BK-000001`, `BK-000002`, ...) for stable snapshots. | C | ✅ |
| TEST-10 | The page publishes how many of its API calls are in flight (`<html data-pending-requests="N">`), so tests wait for `0` instead of for network silence or a fixed time. | S | ✅ |

---

## 6. Non-functional requirements — NFR

| ID | Area | Requirement | Pri | Status |
| --- | --- | --- | --- | --- |
| NFR-01 | Integrity | Under any number of concurrent requests in one server process, no room has overlapping blocking bookings and no workshop is oversold. Verified with at least 10 batches of 10 simultaneous requests. | M | ✅ |
| NFR-02 | Durability | A successful response means the change is committed; it survives a process stop and restart. Starting never resets data. | M | ✅ |
| NFR-03 | Performance | With 5 000 bookings and 20 rooms, `GET /rooms` with a time window and `POST /bookings` answer in under 200 ms at the 95th percentile at 20 requests per second on a developer laptop. | S | ✅ |
| NFR-04 | Performance | The UI's first meaningful paint is under 1.5 s on a local server; no view issues more than 25 requests. | S | 🟡 (the day view makes one request; first paint was not measured) |
| NFR-05 | Security | Passwords hashed with a slow algorithm (PBKDF2-SHA256, ≥ 600 000 iterations, or scrypt). Session cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` when served over HTTPS. State-changing requests from the UI carry a CSRF token. | M | ✅ |
| NFR-06 | Security (see also 4.1) | All user-supplied text is escaped in the UI; responses send `Content-Security-Policy` (no inline script), `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`. | M | ✅ |
| NFR-07 | Security (see also 4.1) | Authorization is checked on the server for every request; hiding a button in the UI is never the only protection. IDs are not guessable sequences (except under TEST-09). | M | ✅ |
| NFR-08 | Accessibility | WCAG 2.2 level AA: full keyboard operation, visible focus, labels on all inputs, errors announced via live regions, colour contrast ≥ 4.5:1, no information conveyed by colour alone, dialogs trap and restore focus. | M | 🟡 (automated: axe WCAG 2.2 A/AA on 23 page states, 3 roles, English and German, phone width, dialogs open, in `e2e/tests/a11y.spec.ts`; it found and fixed a label-in-name defect on the floor tiles (2.5.3) and small checkboxes in Settings (2.5.8). Keyboard, live regions and focus return checked by hand. Still open: a screen-reader session) |
| NFR-09 | Usability | Responsive from 360 px wide; on narrow screens the day view scrolls horizontally and tables become cards. | S | ✅ |
| NFR-10 | Compatibility | Current and previous major versions of Chrome, Edge, Firefox and Safari. Server runs on Windows, macOS and Linux with Python 3.11+. | M | 🟡 (server tests in CI on Windows, Ubuntu and macOS; UI checked in Chromium only) |
| NFR-11 | Internationalization | UI available in English and German; dates and times formatted by locale; all user-visible text in resource files. | C | ✅ |
| NFR-12 | Time zones | Each building has a time zone. Bookings are stored as local wall-clock time plus zone; "now" comparisons use that zone. Bookings across a daylight-saving change keep their wall-clock times. | S | ✅ |
| NFR-13 | Privacy | Only fictional data. Bookings older than 12 months are anonymized (title and attendees removed) by a job. Deactivated users' names are replaced by "Former user" after 30 days. | C | ✅ |
| NFR-14 | Observability | Structured JSON logs with request ID, user ID, method, path, status and duration; no passwords or tokens in logs. `/health` checks the database; `/metrics` exposes request counts and latencies. | S | ✅ |
| NFR-15 | Maintainability | Domain rules covered by automated tests (line coverage ≥ 90 % for `booking/`); each requirement in this document is referenced by at least one test name or docstring. | S | 🟡 (statement coverage of `booking/` under pytest: 2 787 of 2 856 on 2026-12-22; every implemented requirement is cited by an automated test or check since 2026-12-26) |
| NFR-16 | Deployability | Runs with `python run.py` and also as a container image (`docker run -p 8765:8765`) with data on a mounted volume. | C | 🟡 (Dockerfile written; not built here because Docker is not installed on the development machine) |
| NFR-17 | Reliability | Database errors return `503 STORAGE_UNAVAILABLE` and change nothing; the process keeps serving afterwards. | S | ✅ |
| NFR-18 | Deployability | The page and its static files are sent with `Cache-Control: no-cache` (revalidated by ETag), so after an update nobody keeps running old scripts against the new API. | S | ✅ (pytest `test_nfr18_static_files_are_revalidated`; finding E-08) |

---

## 7. Data model (target)

```
Building(id, name, address, timeZone, openingHours[weekday → open, close])
Room(id, buildingId, name, floor, capacity, equipment[], accessibility[], policies, active)
User(id, username, displayName, role, active, passwordHash, delegates[])
Booking(id, roomId, organizerId, createdBy, title, private, attendeeCount, attendees[],
        date, start, end, status, version, requestKey, seriesId?, cancelReason?,
        createdAt, updatedAt, checkedInAt?, releasedAt?)
Series(id, rule, until | count, mode)
Closure(id, buildingId, name, date, start?, end?)
MaintenanceBlock(id, roomId, date, start, end, reason, createdBy)
WaitlistEntry(id, roomId, date, start, end, userId, position, offeredUntil?)
Notification(id, recipientId, type, bookingId?, supportRequestId?, subject, body, createdAt, readAt?)
SupportRequest(id, requesterId, topic, subject, status, bookingId? | roomId?, requestKey, resolution?,
        createdAt, updatedAt, closedAt?, closedBy?, version)
SupportMessage(id, requestId, authorId, fromAdmin, body, createdAt) — never edited or deleted
AuditEntry(id, at, actor, action, entity, entityId, before, after)
ApiToken(id, userId, name, hash, createdAt, lastUsedAt?, revokedAt?)
Session(id) / Reservation(id) — workshop seat desk, unchanged
```

---

## 8. Release history

| Release | Content |
| --- | --- |
| v2.0 | Rooms, search, day view, booking rules BR-01–13, workshop desk, first test hooks |
| v3.0 | Everything else in this document, except the 🟡 items above: accounts and roles, audit, check-in and no-shows, notifications, quotas, attendees, privacy, approval, optimistic locking, buffers, waitlist, recurring bookings, closures, maintenance, buildings and time zones, reports, ICS, versioned and paged API, test API, German UI, responsive layout |
| **v3.1** (now) | Help and support messages (SUP); fixes from the 2026-12-20 exploratory sessions (VIEW-09..14, NOTIF-06); API-09 and API-10; day-first date fields (VIEW-15); the response contract (API-11) |

**Measured for NFR-03** (19 December 2026, Windows 11, AMD Ryzen laptop, Python 3.14.7, `scripts/perf.py --seconds 30 --rate 20`,
5 000 bookings, 20 rooms): search p95 12.5 ms, create p95 10.9 ms, 600 requests, no 5xx. One laptop run; not a capacity statement.

## 9. Open questions

1. Should assistants be able to book **as** the delegator (organizer = delegator) or only **for** them? **Implemented as the first**; `createdBy` records the assistant.
2. Should a released (no-show) booking count against the organizer's daily quota (BR-15)? **Implemented as yes.**
3. Does rescheduling need new approval (BR-18)? **Implemented:** a new date or time sends an approved booking back to `pending`; a title change does not. Rooms cannot be changed on an existing booking.
4. Should the workshop seat desk move under authentication? **Still open.** It stays open by default; `WORKSHOP_OPEN_API=0` closes it.
5. API-08 said unknown fields on `PATCH /bookings/{id}` answer `UNKNOWN_FIELD`, but they answered `VALIDATION_ERROR` (EXPLORATORY.md E-10). **Decided (owner, 2026-12-20): `UNKNOWN_FIELD`**, with the field in `details`; `test_br13_invalid_reschedule_changes_nothing` and `test_sec_api3_no_mass_assignment` now pin it.
6. Six rules the app already followed were not written down, so no test could say whether they were right. They were added to this document on 2026-12-26 as the app has them, **for the owner to confirm**: the floor is a whole number (ROOM-01); a room's own maximum is 15 minutes to 8 hours and a refusal states it (ROOM-07); when a booking counts as past (CAL-04); the count of hidden closed requests follows the filter (SUP-05); API tokens are audited (AUD-01); an offer links to the waitlist (NOTIF-06).
7. Not written down and not tested: the length "Find a time" starts with (60 minutes), and that the day view opens on the building last searched. Are these requirements?
