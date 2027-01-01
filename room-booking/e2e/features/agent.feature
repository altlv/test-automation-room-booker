@bdd @webmcp
Feature: An AI agent books for Ada
  Ada's browser agent can use the page's tools. It acts with Ada's rights only, and it cannot cancel anything
  without Ada saying yes.
  Requirements: AGENT-01, AGENT-02, AGENT-04.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Ada is signed in with an agent in her browser

  Scenario: The agent finds a free room and books it
    When the agent looks for a room for 6 people today from 09:00 to 10:00
    And the agent books the first free room it found as "Agent booked"
    Then Ada's bookings show "Agent booked"

  Scenario: The agent must ask before cancelling, and Ada can say no
    Given Ada has booked "Atlas" today from 09:00 to 10:00 as "Keep this"
    When the agent asks to cancel "Keep this"
    And Ada declines
    Then the agent is told Ada declined
    And "Keep this" is still active

  Scenario: The agent must ask before cancelling, and Ada says yes
    Given Ada has booked "Atlas" today from 09:00 to 10:00 as "Drop this"
    When the agent asks to cancel "Drop this"
    And Ada agrees
    Then "Drop this" is cancelled

  Scenario: The agent cannot book a room that is not available for booking
    Given Fran switches off booking for "Cedar"
    When the agent books "Cedar" today from 11:00 to 12:00 for 4 people as "Not allowed"
    Then the agent is told the room is not available for booking
    And Ada has no bookings
