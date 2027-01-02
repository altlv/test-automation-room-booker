@bdd @rooms
Feature: When a room can be booked
  A room can have a first and a last day, and a switch that stops new bookings. Nobody is offered, or waits for, a room
  they could not book.
  Requirements: ROOM-05, ROOM-10, ROOM-11, BR-26.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario Outline: The first and the last day count
    Given Fran opens "Cedar" for booking from 2027-01-05 to 2027-01-06
    When Ada tries to book "Cedar" on <date>
    Then the answer is "<answer>"

    Examples:
      | date       | answer             |
      | 2027-01-04 | ROOM_OUTSIDE_DATES |
      | 2027-01-05 | booked             |
      | 2027-01-06 | booked             |
      | 2027-01-07 | ROOM_OUTSIDE_DATES |

  Scenario: A confirmed booking moves to the best free room when its room goes off limits
    Given Ada has booked "Cedar" today from 10:00 to 11:00
    When Fran puts "Cedar" off limits today from 10:30
    Then Ada still has "Ember" today
    And Ada is told that her booking was moved to "Ember"
    When Ada moves the booking to "Boreal"
    Then Ada still has "Boreal" today

  Scenario: A booking that ends before the room goes off limits stays
    Given Ada has booked "Cedar" today from 10:00 to 11:00
    When Fran puts "Cedar" off limits today from 11:00
    Then Ada still has "Cedar" today

  Scenario: A request that nobody approved yet is cancelled, and the message names what is free
    Given Fran lets "Cedar" be booked only with approval
    And Ada has booked "Cedar" today from 10:00 to 11:00
    When Fran puts "Cedar" off limits today from 10:00
    Then Ada's request is cancelled and she is told that "Ember" is free

  Scenario: Nobody can book a room that is switched off
    When Fran switches off booking for "Cedar"
    When Ada tries to book "Cedar" on 2027-01-05
    Then the answer is "ROOM_NOT_BOOKABLE"

  Scenario: Taking a room out of service ends the waiting
    Given Cy has booked "Cedar" today from 10:00 to 11:00
    And Bo waits for "Cedar" today from 10:00 to 11:00
    When Fran takes "Cedar" out of service
    Then Bo is not offered "Cedar"
    And Bo is told that "Cedar was taken out of service"
