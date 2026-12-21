@bdd @booking
Feature: Booking rules
  A booking request that breaks a rule is refused with the reason, and nothing is booked.
  Requirements: BR-05 to BR-09.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario Outline: <case> is refused
    When Ada books "Cedar" on <date> from <start> to <end> for 2 people as "Rule check"
    Then the booking is refused with reason "<reason>"
    And Ada has no bookings

    Examples:
      | case                         | date       | start | end   | reason                 |
      | a slot that has started      | 2027-01-04 | 07:45 | 08:30 | BOOKING_IN_PAST        |
      | a Saturday                   | 2027-01-09 | 09:00 | 10:00 | WEEKEND_NOT_BOOKABLE   |
      | after opening hours          | 2027-01-04 | 19:30 | 20:30 | OUTSIDE_OPENING_HOURS  |
      | more than 4 hours            | 2027-01-04 | 09:00 | 13:15 | DURATION_TOO_LONG      |
      | more than 60 days ahead      | 2027-03-10 | 09:00 | 10:00 | BEYOND_BOOKING_HORIZON |
      | times off the 15-minute grid | 2027-01-04 | 09:10 | 10:00 | VALIDATION_ERROR       |
      | end before start             | 2027-01-04 | 10:00 | 09:00 | VALIDATION_ERROR       |
