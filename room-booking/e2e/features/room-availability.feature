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

  Scenario: People with a booking in a room that is switched off choose another one
    Given Ada has booked "Cedar" today from 10:00 to 11:00
    When Fran switches off booking for "Cedar"
    Then Ada is asked to choose another room, such as "Ember"
    When Ada moves the booking to "Ember"
    Then Ada still has "Ember" today

  Scenario: Switching a room off cancels nothing
    Given Cy has booked "Cedar" today from 10:00 to 11:00
    When Fran switches off booking for "Cedar"
    Then Cy still has "Cedar" today
    When Ada tries to book "Cedar" on 2027-01-05
    Then the answer is "ROOM_NOT_BOOKABLE"

  Scenario: Taking a room out of service ends the waiting
    Given Cy has booked "Cedar" today from 10:00 to 11:00
    And Bo waits for "Cedar" today from 10:00 to 11:00
    When Fran takes "Cedar" out of service
    Then Bo is not offered "Cedar"
    And Bo is told that "Cedar was taken out of service"
