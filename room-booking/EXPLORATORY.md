# Exploratory sessions

Hands-on sessions with the running app, written down so every finding leads to a decision: fixed (with the
regression test that came out of it), recorded (not fixed, with the reason), or open (a decision for the owner).

## Sessions on 2026-12-20

**Set-up.** `run.py --reset --profile demo`, `APP_NOW=2027-01-04T09:30` (Monday, office time), port 8799, the
an embedded Chromium browser at 1024 × 768, on Windows 11. Sign-in through the real form with
the seed demo passwords. About 45 minutes in all.

| Charter | Who | Explored |
| --- | --- | --- |
| C-1 | Ada (employee) | Explore the first ten minutes of an attendee's day (sign in, find a room now, book it, check My bookings, notifications, settings) to discover what gets in the way |
| C-2 | Fran (facility admin) | Explore the admin pages (menu, approvals, rooms, users, reports, audit log) to discover what a facilitator cannot do or cannot see |
| C-3 | both | Explore sign-out and switching users on one browser to discover what of one person stays visible to the next |
| C-4 | Ada, Fran | Explore the new help and support pages as both sides, after building them, to discover gaps between the two |

## Findings

| ID | Charter | Finding | Decision | Fix | Regression test |
| --- | --- | --- | --- | --- | --- |
| E-01 | C-1 | At 09:30, Find a room opened at 09:00–10:00: every room said "In the past" and nothing could be booked from the first screen | fixed | Today starts at the next quarter hour (VIEW-12) | `e2e/tests/explore-fixes.spec.ts` E-01; planted defect `find-default-in-the-past` |
| E-02 | C-1, C-2 | Notifications and the audit log showed 10:30 while the header said office time 09:30: they used the browser's time zone | fixed | All date-times in office time (VIEW-10) | E-02 test with the browser set to Tokyo time; `stamps-in-browser-time` |
| E-03 | C-1 | The reminder said "Check in from the booking page: /#bookings?checkIn=BK-…": a raw path, not a link, and a route the app does not use | fixed | Plain sentence that says when check-in opens (the reminder comes 5 minutes before that, which the regression test showed); notifications link to My bookings or the support request (NOTIF-06) | pytest `test_notif02_notif06_…`; E-03 test; `reminder-raw-path` |
| E-04 | C-1 | Check in was offered on tomorrow's bookings; pressing it gave a correct but avoidable error | fixed | API reports `checkInOpen` and `checkInOpensAt`; the row says "Check-in from 09:50" until then (VIEW-13) | pytest `test_chk_window_fields`; E-04 test; `check-in-always-offered` |
| E-05 | C-3 | After sign-out, Ada's booking draft ("Sprint review", Boreal) and the colleague list were still in the page, readable with developer tools by the next person | fixed | Sign-out empties the dialog, the menu, the main area and the cached lists (VIEW-11) | E-05 test; `sign-out-keeps-drafts` |
| E-06 | C-2 | At 1024 px the admin menu scrolled sideways; Audit log, Workshop seats and Settings were off-screen | fixed | The menu wraps from 641 px up; phones keep the sideways scroll (VIEW-09) | E-06 test; `admin-menu-overflows` |
| E-07 | C-2 | The audit log's Who column showed `U-ADA`, not a name | fixed | Names, with the ID in the tooltip (VIEW-14) | E-07 test; `audit-shows-ids` |
| E-08 | C-4 | After restarting the server with new code, the browser kept running the old scripts: no `Cache-Control` on the page or its files, so browsers guess | fixed | `Cache-Control: no-cache` with ETag on `/` and `/static/` (NFR-18) | pytest `test_nfr18_static_files_are_revalidated` |
| E-09 | build of SUP | Several endpoints still repeated unknown field names in their messages (`Unknown fields: …`), which the `!r` check did not see; the waitlist answered them with `VALIDATION_ERROR` against API-08 | fixed | One helper, fixed text; the waitlist now answers `UNKNOWN_FIELD` as API-08 requires | pytest `test_api08_every_unknown_field_…`; the static check now also looks for joined unknown names |
| E-10 | build of SUP | API-08 says unknown fields on `PATCH /bookings/{id}` give `UNKNOWN_FIELD`; they give `VALIDATION_ERROR`, and two tests pin that | fixed (owner decided `UNKNOWN_FIELD`, 2026-12-20) | `PATCH` answers `UNKNOWN_FIELD` with the field in `details`, like every create | `test_br13_invalid_reschedule_changes_nothing`, `test_sec_api3_no_mass_assignment` (both failed with the old code planted back) |
| E-11 | C-1 | Inviting colleagues is a Ctrl-click multi-select list: hard on touch screens and for people who don't know the shortcut | fixed (2026-12-21) | Every multi-choice list (invites, room equipment and accessibility, delegates) is now a list of checkboxes | `explore-fixes.spec.ts` "E-11"; planted defect `invites-ignore-ticks` |
| E-12 | C-1 | The booking toast shows the internal booking ID ("Booked Boreal 09:45–10:45 (BK-f0a11f469394)") | fixed (2026-12-21) | Booked, requested, changed and cancelled messages name the room and time instead, in English and German | `explore-fixes.spec.ts` "E-12"; planted defect `booked-message-shows-id` |
| E-13 | first Firefox and WebKit run | In WebKit (Safari's engine), a click on Cedar, Dune or Ember in the 3D floor view landed on Boreal: the floors shared one layout cell and were lifted apart only by 3D depth, which WebKit ignores when it decides what a click hit. A Safari user could have booked the wrong room. Chromium and Firefox were right | fixed (2026-12-21) | Each floor has its own place in the layout; the stack is still tilted in 3D | `floors.spec.ts` "a click on the middle of any room lands on that room", run in Chromium, Firefox and WebKit |
| E-14 | build of SUP-10 | Two admins could answer the same support request at once: both replies were accepted and nothing warned the second | fixed (2026-12-21) | Support requests have a version; replies and closes from a stale view get 412 and the page shows the new message, keeping the unsent text (SUP-10) | `test_support.py` `test_sup10_*`; `support.spec.ts` "SUP-10"; planted defects `support-reply-without-version`, `support-ignores-version` |
| E-15 | tour screenshots | The date fields followed the browser's language: the tour pictures, taken in a US-English browser, showed 01/05/2027 for Tuesday 5 January, which most readers take for 1 May | fixed (2026-12-21) | Date fields are plain text in DD/MM/YYYY for everyone, checked on the page and converted to ISO for the API (VIEW-15) | `dates.spec.ts`; `dates.feature`; planted defects `date-*` |
| E-16 | contract tests | A workshop reservation's `createdAt` was the real wall-clock time, local and without a time zone (`2026-12-21T18:47:40`), while every other timestamp is UTC with `+00:00` (API-07) and follows the app clock. Found by the first run of the API contract check, not by a person | fixed (2026-12-21) | Reservations take their time from the app clock, in UTC | `test_api07_e16_reservation_created_at_is_utc_from_the_app_clock`; the contract's timestamp pattern |

**Checked and fine** (so nobody re-checks them blind): a wrong password gives one message for both wrong name and
wrong password; an admin cannot demote or deactivate themselves; taking a room out of service asks first; the
Reports range (last 7 days, holidays excluded) gave the right zero for rooms booked only next week; the only console
errors were the expected 401s before sign-in and the 422 from E-04.

## Not covered by these sessions

Screen readers, phones and tablets, German, and very long conversations. Firefox and WebKit are now covered by the
automated browser tests (E-13 came from their first run), and two admins answering at once by SUP-10 (E-14), but
neither was explored by hand.
