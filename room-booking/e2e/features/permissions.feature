@bdd @users
Feature: Who may manage what
  A facility admin may do everything, and can let someone else manage single things. Nobody else can hand out rights.
  Requirements: AUTH-03, AUTH-08.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario Outline: One permission opens one thing
    When Fran lets Bo manage "<permission>"
    Then Bo may <allowed>
    And Bo may not <refused>

    Examples:
      | permission | allowed               | refused               |
      | floors     | add a floor           | add a room            |
      | rooms      | add a room            | close the building    |
      | closures   | close the building    | change the rules      |
      | settings   | change the rules      | read the audit log    |
      | audit      | read the audit log    | add a floor           |
      | approvals  | see what needs approval | give themself more rights |

  Scenario: Every permission together is still not an admin
    When Fran lets Bo manage "floors, rooms, closures, waitlist, bookings, approvals, support, reports, audit, settings"
    Then Bo may add a room
    And Bo may not give themself more rights

  Scenario: A permission ends as soon as it is taken away
    When Fran lets Bo manage "rooms"
    And Fran lets Bo manage ""
    Then Bo may not add a room
