# Architecture: Room Booking

How the app is built, in UML diagrams drawn from the code (January 2027, schema version 12). The diagrams are
[Mermaid](https://mermaid.js.org/) source, so GitHub shows them in place; the same diagrams are exported as SVG in
[docs/architecture/](docs/architecture/) for slides and for viewers without Mermaid. Requirement IDs refer to
[REQUIREMENTS.md](REQUIREMENTS.md).

In one paragraph: one Python process (FastAPI on uvicorn) serves a JSON API under `/api/v1/` and a plain-JavaScript
page from `/static/`. All state lives in one SQLite file. Every write runs under one process lock inside one
transaction, which also writes the audit entry and the notifications it causes, so a change and its record never
come apart. A background thread runs six scheduled jobs on the app's own clock, which tests can freeze and move.
Nothing leaves the process: notifications go to an internal outbox.

1. [Context](#1-context) · 2. [Deployment](#2-deployment) · 3. [Server components](#3-server-components) ·
4. [Page components](#4-page-components) · 5. [Data model](#5-data-model) · 6. [Request pipeline](#6-request-pipeline) ·
7. [Booking a room](#7-booking-a-room) · 8. [A support request](#8-a-support-request) · 9. [State machines](#9-state-machines) ·
10. [Test harness](#10-test-harness) · [How to change the diagrams](#how-to-change-the-diagrams)

## 1. Context

Who uses the system and what it talks to. It has no outside dependencies: no email server, identity provider or
calendar service (REQUIREMENTS 2.3).

```mermaid
flowchart LR
  attendee["Attendee<br/>(employee, assistant)<br/>books rooms, manages own bookings,<br/>asks for help"]
  admin["Facility admin<br/>approves, runs rooms and closures,<br/>answers support requests"]
  auditor["Auditor<br/>reads everything,<br/>changes nothing"]
  agent["AI agent in the browser<br/>(WebMCP tools)"]
  scripts["Scripts and API tests<br/>(Bearer token)"]
  tests["Test suites<br/>(pytest, Playwright, BDD)"]
  app(["Room Booking<br/>one Python process + one SQLite file"])
  attendee -- "browser" --> app
  admin -- "browser" --> app
  auditor -- "browser" --> app
  agent -- "tools registered by the page,<br/>same API and rules" --> app
  scripts -- "JSON API /api/v1" --> app
  tests -- "API, page, test API /test/*" --> app
  app -. "calendar files (.ics)<br/>downloaded by people" .-> attendee
```

## 2. Deployment

What runs where. `run.py --reset` creates the database; `run.py` serves it. One process per database: the write lock
is in memory, so a second process on the same file is not supported (TEST-STRATEGY, "Not tested").

```mermaid
flowchart TB
  subgraph browser["Browser (tests run in Chromium, Firefox and WebKit)"]
    page["Single page: index.html<br/>+ ES modules in /static/js<br/>+ i18n JSON (en, de)"]
    webmcp["navigator.modelContext<br/>(WebMCP, only where the browser offers it)"]
    page -- "registers tools" --> webmcp
  end
  subgraph host["Host: 127.0.0.1:8765 by default (HOST, PORT)"]
    subgraph proc["Python process: uvicorn + FastAPI (run.py)"]
      api["HTTP layer<br/>booking/api.py"]
      services["Domain services<br/>booking/*.py"]
      sched["Scheduler thread<br/>6 jobs every 30 s<br/>(RUN_SCHEDULER=0: off)"]
      clock["Clock<br/>real, frozen (APP_NOW) or moved"]
      api --> services
      sched --> services
      services --> clock
    end
    db[("SQLite file<br/>$DATA_DIR/booking.db<br/>+ .fixture-owner marker")]
    services -- "one lock + BEGIN IMMEDIATE<br/>per write" --> db
  end
  page -- "HTTP (HTTPS only behind a proxy): JSON /api/v1,<br/>cookie + X-CSRF-Token or Bearer" --> api
  page -- "GET /, /static/*<br/>Cache-Control: no-cache" --> api
```

## 3. Server components

The Python packages and who calls whom (`booking/`). `api.py` builds one instance of each service in `create_app()`
and hands them the shared `Store` and `Settings`. Services never call the HTTP layer; `errors.AppError` carries every
rejection up to it.

```mermaid
flowchart TB
  api["api.py: HTTP layer<br/>routes, middleware, authentication,<br/>rate limit, test API"]
  subgraph domain["Domain services (booking/*.py)"]
    direction TB
    bookings["bookings.py<br/>BookingService: rules BR-*,<br/>approval, check-in, no-shows"]
    subgraph uses["build on the booking rules"]
      series["series.py<br/>recurring bookings"]
      waitlist["waitlist.py<br/>offers when a slot frees"]
      closures["closures.py<br/>closures, maintenance"]
      support["support.py<br/>help requests, inbox"]
      users["users.py<br/>accounts, sessions,<br/>tokens, delegation"]
      jobs["jobs.py<br/>Scheduler, 6 jobs"]
      calendar["calendar_export.py<br/>.ics files, feed"]
    end
    rooms["rooms.py<br/>buildings, rooms, search,<br/>opening hours, overlap"]
    floors["floors.py<br/>floors of a building"]
    configuration["configuration.py<br/>booking rules changed<br/>in the app"]
    reports["reports.py<br/>utilization, CSV"]
    workshops["workshops.py<br/>hackathon seat desk<br/>(own tables only)"]
    uses -- "call" --> bookings
    bookings -- "opening hours, overlap,<br/>closures" --> rooms
    reports -- "rooms, opening hours" --> rooms
    floors -- "buildings" --> rooms
  end
  subgraph shared["Shared by every service"]
    direction LR
    audit["audit.py<br/>append-only trail"]
    notif["notifications.py<br/>internal outbox"]
    model["model.py<br/>Actor, permissions"]
    errors["errors.py<br/>AppError"]
    db["db.py<br/>Store, schema, IDs"]
    config["config.py<br/>Settings, Clock"]
    helpers["timeutil.py, paging.py, matching.py,<br/>security.py: dates, lists,<br/>search by name, passwords"]
  end
  api -- "one instance of each,<br/>built in create_app()" --> domain
  domain -- "write audit and notifications<br/>in the same transaction" --> shared
```

`bookings.py` is the centre: series, closures, support, users, the jobs and the calendar export import it, and the
waitlist is handed the booking service, so all of them reuse its rules (quotas, approval, status changes) rather than
repeat them. Not shown: `contract.py` (the response schemas in the published API contract) and `seeds.py` (the demo data and
its profiles). That is why a planted defect there fails tests across many features. The room rules themselves (opening
hours, overlap, closures) live in `rooms.py`, which bookings and reports both use. `workshops.py` touches only its own
two tables.

## 4. Page components

The browser side (`static/js/`): ES modules, no framework, no build step. Every view renders from an API response;
nothing is assumed to succeed (`core.js`).

```mermaid
flowchart TB
  app["app.js<br/>session, menu by role and permissions, hash routes,<br/>clock, unread count, sign-out cleanup"]
  core["core.js<br/>api() with CSRF, t() translations,<br/>office-time formatting, forms, dialogs"]
  dialog["booking-dialog.js<br/>book, change, cancel, history"]
  rooms["views-rooms.js<br/>Find a room, Day, Week"]
  floors["views-floors.js<br/>Floor view (CSS 3D)"]
  bookings["views-bookings.js<br/>My bookings, All bookings,<br/>Approvals, Waitlist, Notifications"]
  support["views-support.js<br/>Help and support, Support inbox"]
  admin["views-admin.js<br/>floors, rooms, closures, waitlist,<br/>users, configuration"]
  other["views-other.js<br/>Settings, Reports, Audit log,<br/>Workshop seats, sign-in"]
  webmcp["webmcp.js<br/>agent tools"]
  match["match.js<br/>search by name"]
  app --> rooms & floors & bookings & support & admin & other & webmcp
  rooms & floors & bookings --> dialog
  other --> webmcp
  rooms & bookings & admin --> match
  app & dialog & rooms & floors & bookings & support & admin & other & webmcp --> core
```

| Route | Module | Who sees it (VIEW-01) |
| --- | --- | --- |
| `#/find`, `#/schedule`, `#/week` | views-rooms.js | everyone |
| `#/floors` | views-floors.js | everyone |
| `#/bookings`, `#/notifications` | views-bookings.js | everyone (own items) |
| `#/waitlist` | views-bookings.js | employee, assistant, admin |
| `#/all`, `#/approvals` | views-bookings.js | admin, auditor, or anyone with the permission (AUTH-08) |
| `#/help` | views-support.js | everyone (own requests) |
| `#/support` | views-support.js | admin, or anyone with the permission |
| `#/admin` | views-admin.js | admin, or anyone with a permission for one of its sections (AUTH-08) |
| `#/reports`, `#/audit` | views-other.js | admin, auditor, or anyone with the permission |
| `#/settings`, `#/workshops` | views-other.js | everyone |

## 5. Data model

The tables in `db.py` as a UML class diagram (key attributes only; IDs are random, such as `BK-1a2b3c4d5e6f`, or
sequential with `DETERMINISTIC_IDS=1`). Nothing a person sees is ever hard-deleted: bookings, waitlist entries and
support requests change status, and the audit log is append-only. Two things are deleted for real: closures (the
audit log keeps a copy) and attendee lists of anonymized bookings (NFR-13).

### 5a. Rooms and bookings

```mermaid
classDiagram
  direction TB
  class Building {
    id
    name
    timeZone
    openingHours
  }
  class Floor {
    id: whole number, per building
    name
    active
  }
  class Room {
    id
    name
    capacity
    sizeM2, notes
    equipment, accessibility
    maxDurationMin
    requiresApproval
    bufferMin
    checkInRequired
    active
    activeFrom?, activeTo?
    bookable
    off_from
  }
  class Closure {
    id
    name
    date, start?, end?
  }
  class MaintenanceBlock {
    id
    date, start, end
    reason
    active
  }
  class Booking {
    id
    title
    private
    attendeeCount
    date, start, end
    status
    version
    requestKey
    createdBy
    requestedBy
    cancelReason
  }
  class Series {
    id
    rule
    mode
    requestKey
  }
  class WaitlistEntry {
    id
    date, start, end
    status
    seq
    offeredUntil
  }
  class User {
    id
    username
    displayName
    role
  }
  Building "1" *-- "many" Floor
  Floor "1" -- "many" Room : is on
  Building "1" -- "many" Closure
  Room "1" -- "many" MaintenanceBlock
  Room "1" -- "many" Booking
  Room "1" -- "many" WaitlistEntry
  Series "1" o-- "many" Booking : occurrences
  User "1" -- "many" Booking : organizes
  User "1" -- "many" Booking : made (createdBy)
  User "many" -- "many" Booking : attends
  User "1" -- "many" WaitlistEntry : contact person
  WaitlistEntry "0..1" -- "0..1" Booking : claimed as
```

### 5b. People, messages and the record

```mermaid
classDiagram
  direction TB
  class User {
    id
    username
    displayName
    role: employee, assistant, admin, auditor
    active
    passwordHash
    feedToken
    permissions
    lastSignIn
  }
  class Configuration {
    key: a booking rule
    value
  }
  class AuthSession {
    id
    csrf
    lastSeen
  }
  class ApiToken {
    id
    name
    hash
    revokedAt
  }
  class Notification {
    id
    type
    subject
    body
    readAt
  }
  class SupportRequest {
    id
    topic
    subject
    status
    requestKey
    resolution
    closedAt
    version
  }
  class SupportMessage {
    id
    fromAdmin
    body
    createdAt
  }
  class AuditEntry {
    seq
    at
    actor, via, requestId
    action
    entity, entityId
    before, after
  }
  class Booking
  class Room
  User "many" -- "many" User : delegates to
  User "1" -- "many" AuthSession
  User "1" -- "many" ApiToken
  User "1" -- "many" Notification : receives
  User "1" -- "many" SupportRequest : asks
  SupportRequest "1" *-- "many" SupportMessage
  SupportRequest "many" -- "0..1" Booking : about
  SupportRequest "many" -- "0..1" Room : about
  Notification "many" -- "0..1" Booking : about
  Notification "many" -- "0..1" SupportRequest : about
  AuditEntry ..> User : actor
  AuditEntry ..> Booking : entity, one of many kinds
```

Not shown: `notification_prefs` (per user and type), `login_failures` (for the lockout), `id_counters` and `meta`
(schema version), and the hackathon tables `sessions` and `reservations` used only by `workshops.py`.

## 6. Request pipeline

Every API call, from the browser to the database and back. The two middlewares run in this order because Starlette
runs the last-registered one first. A rejection at any step is one `AppError`, rendered as
`{"error": {"code", "message", "details?", "requestId"}}` (API-01).

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser or client
  participant E as envelope middleware
  participant G as guard middleware
  participant R as Route (api.py)
  participant A as authenticate()
  participant S as Service
  participant DB as Store (SQLite)
  B->>E: HTTP request
  E->>E: request ID (keep the caller's if safe, else new)
  E->>G: next
  G->>G: Host allow-list (DNS rebinding), body size, no chunked body
  alt host or size not allowed
    G-->>B: 403 HOST_FORBIDDEN / 413 / 411
  end
  G->>R: route matched
  R->>A: dependency: current user
  A->>A: session cookie or Bearer token, X-CSRF-Token on cookie writes, rate limit
  alt not signed in, bad CSRF token or too many requests
    A-->>B: 401 / 403 CSRF_TOKEN_INVALID / 429 RATE_LIMITED
  end
  A-->>R: Actor (id, role, delegators)
  R->>S: call with Actor and payload
  S->>S: validate (unknown fields, types, lengths)
  S->>DB: write(): process lock, BEGIN IMMEDIATE
  S->>DB: rules read, change written, audit entry, notifications
  DB-->>S: COMMIT (or ROLLBACK on any error)
  S-->>R: result
  R-->>E: JSON response
  E->>E: security headers, X-Request-Id, Cache-Control, metrics, JSON log line
  E-->>B: response
```

## 7. Booking a room

`POST /api/v1/bookings` through `BookingService.create_in()`. The request key is checked before the room, so a retry
gets the first answer back even if something changed since (BR-11).

```mermaid
sequenceDiagram
  autonumber
  actor Ada as Ada (page)
  participant API as api.py
  participant BS as BookingService
  participant DB as SQLite (one transaction)
  participant AU as audit
  participant NO as notifications
  Ada->>API: POST /bookings {roomId, date, start, end, attendeeCount, requestKey, ...}
  API->>BS: create(actor, payload)
  BS->>BS: unknown fields, title, private, organizer, attendees
  BS->>DB: find booking by requestKey
  alt key seen before
    alt same content and same author
      BS-->>Ada: 200 the original booking (replay)
    else different content
      BS-->>Ada: 409 IDEMPOTENCY_KEY_REUSED
    end
  end
  BS->>BS: _check(): opening hours, weekday, holiday, closure,<br/>maintenance, horizon, length, capacity, roles,<br/>overlap + cleaning buffer, quotas
  alt a rule fails
    BS-->>Ada: 422 with the rule's code (for example OUTSIDE_OPENING_HOURS),<br/>or 409 BOOKING_CONFLICT for an overlap
  end
  BS->>DB: INSERT booking (pending if approval is needed, else active) + attendees
  BS->>AU: BOOKING_CREATED, with a snapshot
  alt pending
    BS->>NO: BOOKING_PENDING to the organizer and everyone who may approve
  else active
    BS->>NO: BOOKING_CREATED to the organizer and attendees
  end
  DB-->>BS: COMMIT
  BS-->>Ada: 201 booking (version 1, checkInOpen, checkInOpensAt)
```

## 8. A support request

Both sides of a help request (SUP). Notifications and the audit trail carry the subject and status, never the message
text (SUP-06, SUP-08). Anyone but the requester and admins gets 404 for the request (SUP-02, API-09).

```mermaid
sequenceDiagram
  autonumber
  actor Ada as Ada (#/help)
  participant API as api.py
  participant SS as SupportService
  participant DB as SQLite
  participant NO as notifications
  actor Fran as Fran (#/support)
  Ada->>API: POST /support/requests {topic, subject, message, roomId?, requestKey}
  API->>SS: create()
  SS->>DB: same requestKey? replay (200) or 409
  SS->>DB: count Ada's requests in the last hour
  alt 5 already
    SS-->>Ada: 429 SUPPORT_LIMIT, Retry-After
  end
  SS->>DB: INSERT request (open) + first message, audit SUPPORT_CREATED
  SS->>NO: SUPPORT_NEW to everyone who may answer (subject only)
  SS-->>Ada: 201 request
  Fran->>API: GET /support/inbox (open and answered, closed hidden)
  Fran->>API: POST /support/requests/{id}/messages {message}, If-Match "version"
  API->>SS: reply()
  alt someone changed it since Fran loaded it
    SS-->>Fran: 412 PRECONDITION_FAILED, page reloads and keeps her text (SUP-10)
  end
  SS->>DB: INSERT message (fromAdmin), status answered, version + 1, audit SUPPORT_REPLIED
  SS->>NO: SUPPORT_REPLY to Ada (cannot be switched off)
  Ada->>API: GET /me/notifications, then the link #/help?id=...
  Ada->>API: POST /support/requests/{id}/messages (follow-up)
  SS->>DB: status open again, SUPPORT_NEW (follow-up) to admins
  Fran->>API: POST /support/requests/{id}/close {resolution?}
  SS->>DB: status closed, audit SUPPORT_CLOSED
  SS->>NO: SUPPORT_REPLY "Closed: ..." to Ada
  Ada->>API: POST .../messages
  API-->>Ada: 409 SUPPORT_REQUEST_CLOSED
```

## 9. State machines

### Booking

`TRANSITIONS` in `bookings.py` guards every status change; anything else is `409 INVALID_STATUS_TRANSITION`. A
reschedule is the one change outside that table: moving an approval room's booking sends it back to `pending`
(open question 3).

```mermaid
stateDiagram-v2
  [*] --> pending: created, needs approval (BR-18)
  [*] --> active: created
  pending --> active: admin approves
  pending --> rejected: admin rejects, or nobody decides by its start
  pending --> cancelled: organizer or delegate cancels
  active --> pending: rescheduled in an approval room
  active --> checked_in: check-in, 10 min before to 15 min after start (CHK-01)
  active --> cancelled: by a person, or by the system: closure, maintenance, user<br/>deactivated, room off limits and none free
  active --> released: nobody checked in 15 min after start (CHK-02)
  checked_in --> [*]
  cancelled --> [*]
  released --> [*]
  rejected --> [*]
  note right of released
    cancelled, released and rejected are
    "removed": hidden by default, never deleted
  end note
```

### Support request

```mermaid
stateDiagram-v2
  [*] --> open: requester writes
  open --> answered: an admin replies
  answered --> open: requester follows up
  open --> closed: requester or admin closes
  answered --> closed: requester or admin closes
  closed --> open: an admin reopens
  note right of closed
    no more messages (409);
    hidden in the inbox unless asked
  end note
```

### Waitlist entry

```mermaid
stateDiagram-v2
  [*] --> waiting: joins for a booked slot
  waiting --> offered: the slot frees, first in line (30 min to claim)
  offered --> claimed: books it through the offer
  offered --> expired: 30 minutes pass (job expire-waitlist-offers)
  waiting --> left: leaves the list
  offered --> left: leaves the list
  offered --> waiting: the room is switched off, the place in line stays
  note right of left
    also when the room or its dates end,
    or the person is deactivated
  end note
  claimed --> [*]
  expired --> [*]
  left --> [*]
```

### Scheduled jobs

| Job (`jobs.JOBS`) | What it does | Requirement |
| --- | --- | --- |
| `release-no-shows` | releases active bookings with no check-in 15 minutes after start | CHK-02 |
| `reject-stale-pending` | rejects requests that nobody decided by their start | BR-18 |
| `send-reminders` | reminds the organizer 15 minutes before start, with when check-in opens | NOTIF-02, NOTIF-06 |
| `expire-waitlist-offers` | expires unclaimed offers, offers the slot to the next person | BR-22 |
| `anonymize-old-data` | strips titles and attendees from bookings older than 12 months | NFR-13 |
| `purge-sessions` | ends expired sign-in sessions | AUTH-01 |

Every job is idempotent: running it twice changes things once. Tests run them on demand through
`POST /api/v1/test/jobs/{name}/run` instead of waiting for the scheduler.

## 10. Test harness

How the test layers reach the app (TEST-STRATEGY.md). pytest calls the app in-process; Playwright and BDD start a real
server per test.

```mermaid
flowchart LR
  subgraph py["pytest (tests/)"]
    pt["test_*.py"]
    tc["FastAPI TestClient<br/>in-process, tmp_path DATA_DIR,<br/>frozen Clock, cheap PBKDF2"]
    pt --> tc
  end
  subgraph pw["Playwright (e2e/)"]
    specs["tests/*.spec.ts"]
    bdd["features/*.feature<br/>+ steps/*.ts (playwright-bdd)"]
    fx["support/fixtures.ts<br/>app, as(user), signIn, agent"]
    srv["support/app-server.ts<br/>free port, own DATA_DIR"]
    poly["agent-polyfill.js<br/>WebMCP host stand-in"]
    specs & bdd --> fx
    fx --> srv
    fx --> poly
  end
  subgraph proc["One app per Playwright test"]
    reset["run.py --reset --profile X"]
    run["run.py<br/>ENABLE_TEST_API=1<br/>APP_NOW=2027-01-04T08:00"]
    reset --> run
  end
  nc["scripts/negative-controls.mjs<br/>plants one defect, runs everything,<br/>restores the file"]
  app[["booking/ + static/"]]
  tc --> app
  srv --> reset
  run --> app
  fx -- "setup and read-back via API<br/>(Bearer from /test/session)" --> run
  fx -- "browser page (Chromium,<br/>Firefox, WebKit)" --> run
  nc -. "edits and restores" .-> app
  nc -. "runs" .-> pw
```

## How to change the diagrams

Edit the Mermaid blocks in this file; GitHub shows the change at once. Then refresh the SVG copies:

```sh
cd room-booking/e2e
npm run diagrams       # e2e/scripts/render-diagrams.mjs: writes docs/architecture/*.svg from the blocks above
```

It renders with the `mermaid` package inside Playwright's Chromium, so it needs nothing beyond the test setup. It
fails if a block does not parse, so a broken diagram cannot be committed silently. Keep the diagrams
true to the code: when a module, table, status or job changes, change its diagram in the same commit.
