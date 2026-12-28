@bdd @admin
Feature: Floors and rooms
  The facility team decides which floors a building has and which rooms are on them. A floor in use cannot disappear.
  Requirements: ROOM-01, ROOM-07, ROOM-09.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: A new floor gets a room that people can book
    When Fran adds floor 5 "Library" to Harbour HQ
    And Fran adds the room "Quiet" on floor 5 with 4 seats and 12 square metres
    Then Ada finds "Quiet" on "Library"

  Scenario: A floor with rooms cannot be removed
    When Fran removes floor 3 of Harbour HQ
    Then this is refused because "Ember" is still on it

  Scenario: A room is booked for the whole day
    When Ada books "Cedar" on 2027-01-05 from 07:00 to 21:30 for 8 people as "Off-site"
    Then "Off-site" is booked for Ada from 07:00 to 21:30

  Scenario: A room's own limit is shorter
    When Ada books "Kiln" on 2027-01-05 from 09:00 to 11:15 for 2 people as "Too long"
    Then the booking is refused with reason "DURATION_TOO_LONG"
