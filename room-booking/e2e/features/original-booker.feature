@bdd @booking
Feature: The person who made a booking
  A booking always names who made it. That person can cancel it, or end it sooner, even when the meeting is someone
  else's. Only the organizer, their delegates and facility admins can change it.
  Requirements: BR-24, CHK-03.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Cy has booked "Cedar" for Ada today from 10:00 to 12:00 as "Board prep"

  Scenario: Everyone sees who booked the room
    Then Bo sees that "Board prep" was booked by "Cy Okafor"

  Scenario: The booker cancels, although Cy no longer works for Ada
    Given Cy no longer books for Ada
    When Cy cancels "Board prep"
    Then "Board prep" is cancelled
    And "Cedar" is free today from 07:00 to 21:30

  Scenario: The booker ends the meeting sooner
    Given it is now 10:40
    When Cy ends "Board prep"
    Then "Cedar" is free today from 10:45 to 21:30

  Scenario: Someone who has nothing to do with it can do neither
    When Bo cancels "Board prep"
    Then "Board prep" is still booked
