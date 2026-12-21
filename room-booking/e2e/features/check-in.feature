@bdd @check-in
Feature: Check-in and no-shows
  A booked room that nobody uses is given back. If nobody checks in within 15 minutes of the start, the booking is
  released. Released bookings stay on record.
  Requirements: CHK-01, CHK-02, NOTIF-02, NOTIF-06, VIEW-03a.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Ada has booked "Atlas" today from 09:00 to 10:00 as "Planning"

  Scenario: Checking in on time keeps the room
    Given it is now 08:55
    When Ada checks in to "Planning"
    Then "Planning" is checked in

  Scenario: The reminder says when check-in opens
    Given it is now 08:45
    When the reminders are sent
    Then Ada is reminded that "Planning" starts at 09:00 and check-in opens at 08:50
    And the reminder holds no link to copy by hand

  Scenario: Checking in too early is refused
    Given it is now 08:45
    When Ada checks in to "Planning"
    Then the check-in is refused
    And "Planning" is still active

  Scenario: Nobody checks in, so the room is released
    Given it is now 09:16
    When the release of no-shows runs
    Then "Planning" is released because nobody showed up
    And "Atlas" is free again today from 09:30 to 10:00

  Scenario: A facilitator sees the released booking only when asking for removed bookings
    Given it is now 09:16
    And the release of no-shows has run
    When Fran opens All bookings
    Then Fran does not see "Planning" and is told 1 removed booking is hidden
    When Fran shows removed bookings
    Then Fran sees "Planning" as released
