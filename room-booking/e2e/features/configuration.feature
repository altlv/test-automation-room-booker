@bdd @settings
Feature: The facility team changes the rules
  Rules apply to new bookings. Bookings already made stay, unless the building is no longer open then and the team confirms.
  Requirements: CONF-01, CONF-02.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: A shorter limit holds for new bookings only
    Given Cy has booked "Cedar" today from 10:00 to 13:00
    When Fran sets "maxDurationMinutes" to 30
    Then Cy still has "Cedar" today
    When Ada tries to book "Boreal" on 2027-01-05
    Then the answer is "DURATION_TOO_LONG"

  Scenario: How far ahead can be booked
    When Fran sets "horizonDays" to 2
    And Ada tries to book "Boreal" on 2027-01-07
    Then the answer is "BEYOND_BOOKING_HORIZON"

  Scenario: Shorter opening hours ask first
    Given Cy has booked "Cedar" today from 18:00 to 19:00
    When Fran closes Harbour HQ at 17:00 every day
    Then the team is told that 1 booking is in the way
    And Cy still has "Cedar" today
