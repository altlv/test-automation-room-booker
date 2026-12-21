@bdd @approval
Feature: Approval for the boardroom
  The Aurora boardroom can only be booked by assistants and admins, and every booking needs a facility admin's
  approval. The organiser is told the outcome.
  Requirements: BR-18, NOTIF-01.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: An employee may not book the boardroom
    When Ada books "Aurora boardroom" today from 11:00 to 12:00 for 4 people as "Board prep"
    Then the booking is refused with reason "ROOM_RESTRICTED"

  Scenario: An assistant's booking waits for approval and is approved
    When Cy books "Aurora boardroom" today from 11:00 to 12:00 for 10 people as "Board meeting"
    Then the booking is waiting for approval
    When Fran approves "Board meeting"
    Then "Board meeting" is active
    And Cy is told the booking was approved

  Scenario: A rejected booking keeps the reason and frees the slot
    When Cy books "Aurora boardroom" today from 11:00 to 12:00 for 10 people as "Board meeting"
    And Fran rejects "Board meeting" because "Reserved for the audit"
    Then "Board meeting" is rejected with the reason "Reserved for the audit"
    And Cy is told the booking was rejected
    And "Aurora boardroom" is free again today from 11:00 to 12:00
