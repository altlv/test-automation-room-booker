@bdd @closures
Feature: Building closures
  When a facility admin closes a building, nobody can book it for that time, and bookings already made are cancelled
  only after the admin has seen and confirmed them.
  Requirements: CLOS-02, CLOS-03.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Ada has booked "Cedar" today from 09:00 to 10:00 as "Sprint review"

  Scenario: The admin is shown the affected bookings first
    When Fran closes Harbour HQ today from 09:00 to 10:00 for "Fire drill"
    Then the closure is held back because 1 booking is affected
    And "Sprint review" is still active

  Scenario: Confirming the closure cancels the affected booking and tells the organiser
    When Fran closes Harbour HQ today from 09:00 to 10:00 for "Fire drill" and confirms
    Then "Sprint review" is cancelled because of the closure
    And Ada is told the booking was cancelled
    And nobody can book "Boreal" today from 09:00 to 10:00
