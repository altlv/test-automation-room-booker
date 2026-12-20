@bdd @floors
Feature: Choosing a room on the floor plan
  The floor view shows every room of a building, floor by floor, coloured by whether it is free for the chosen
  slot. A free room can be booked from the plan.
  Requirements: VIEW-08.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Ada sees which rooms are taken and books a free one from the plan
    Given Bo has booked "Cedar" today from 09:00 to 10:00
    When Ada opens the floor view for Harbour HQ today from 09:00 to 10:00
    Then Ada sees 3 floors
    And "Cedar" is shown as booked and "Dune" as free
    When Ada books "Dune" from the floor plan as "Quick call"
    Then "Dune" is shown as booked
    And Ada's bookings show "Quick call" in "Dune" from 09:00 to 10:00
