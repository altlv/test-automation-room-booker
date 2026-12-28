@bdd @search
Feature: Finding things by name
  People type names in a hurry. An exact match always wins; only when there is none do similar names appear.
  Requirements: SRCH-08, BR-17.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario Outline: Finding a room
    When Ada searches for a room called "<typed>"
    Then the search finds "<found>" <how>

    Examples:
      | typed  | found  | how              |
      | boreal | Boreal | exactly          |
      | BOREAL | Boreal | exactly          |
      | boreel | Boreal | as a similar one |
      | broeal | Boreal | as a similar one |
      | xyzzy  |        | exactly          |

  Scenario: A private title stays private
    Given Cy has booked "Cedar" today from 10:00 to 11:00 as "Redundancies", privately
    When Bo searches the bookings for "Redundancies"
    Then the search finds "" exactly
    When Cy searches the bookings for "Redundancies"
    Then the search finds "Redundancies" exactly
