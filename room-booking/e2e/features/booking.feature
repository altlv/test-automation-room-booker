@bdd @booking
Feature: Booking a meeting room
  People book rooms for a time slot. A room is never double-booked, and a retried request never books twice.
  Requirements: BR-04, BR-10, BR-11, BR-20.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Ada books a free room
    When Ada books "Cedar" today from 09:00 to 10:00 for 6 people as "Test strategy sync"
    Then the booking is confirmed
    And Ada's bookings show "Test strategy sync" in "Cedar" from 09:00 to 10:00

  Scenario: Back-to-back bookings are fine, overlapping ones are not
    Given Bo has booked "Cedar" today from 09:00 to 10:00
    When Ada books "Cedar" today from 10:00 to 11:00 for 2 people as "Right after"
    Then the booking is confirmed
    When Ada books "Cedar" today from 09:30 to 10:30 for 2 people as "Overlapping"
    Then the booking is refused because the room is already booked
    And "Cedar" has 2 bookings today

  Scenario: A room is not booked for more people than it seats
    When Ada books "Atlas" today from 09:00 to 10:00 for 5 people as "Too many"
    Then the booking is refused because the room is too small
    And Ada has no bookings

  Scenario: Retrying the same request returns the first booking instead of booking twice
    When Ada books "Dune" today from 09:00 to 10:00 for 1 person as "Phone call" with request key "retry-1"
    And Ada sends the same request again with request key "retry-1"
    Then both answers are the same booking
    And Ada has 1 booking

  Scenario: Ember needs 15 minutes of cleaning after each meeting
    Given Bo has booked "Ember" today from 09:00 to 10:00
    When Ada books "Ember" today from 10:00 to 11:00 for 4 people as "Too soon"
    Then the booking is refused because the room is already booked
    When Ada books "Ember" today from 10:15 to 11:00 for 4 people as "After cleaning"
    Then the booking is confirmed
