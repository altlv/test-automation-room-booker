@bdd @exercise
Feature: Cleaning time after big meetings
  Worked solution to exercise 10 in EXERCISES.md. Ember is cleaned for 15 minutes after every booking.
  Requirements: BR-10, BR-20.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Ada has booked "Ember" today from 09:00 to 10:00

  Scenario: Nobody can book Ember while it is being cleaned
    When Bo books "Ember" today from 10:00 to 11:00 for 4 people as "Too soon"
    Then the booking is refused because the room is already booked
    And Bo has no bookings

  Scenario: Ember can be booked again once it is clean
    When Bo books "Ember" today from 10:15 to 11:15 for 4 people as "After cleaning"
    Then the booking is confirmed
