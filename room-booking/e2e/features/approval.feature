@bdd @approval
Feature: Approval for the boardroom
  Everybody who books rooms can ask for the Aurora boardroom, and every booking of it needs a facility admin's
  approval. The organiser is told the outcome.
  Requirements: ROOM-07, BR-18, NOTIF-01.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario Outline: <who>'s booking waits for approval and is approved
    When <who> books "Aurora boardroom" today from 11:00 to 12:00 for 10 people as "Board meeting"
    Then the booking is waiting for approval
    When Fran approves "Board meeting"
    Then "Board meeting" is active
    And <who> is told the booking was approved

    Examples:
      | who |
      | Ada |
      | Cy  |

  Scenario Outline: A request that nobody decided at <time> <outcome>
    When Ada books "Ember" today from 11:00 to 12:00 for 14 people as "Team day"
    And it is now <time>
    And the overdue requests are checked
    Then "Team day" <outcome>

    Examples:
      | time  | outcome |
      | 10:59 | still waits for approval |
      | 11:00 | is rejected with the reason "Nobody decided before it was due to start" |

  Scenario: Only an admin approves their own request
    Given Fran lets Bo manage "approvals"
    When Bo books "Aurora boardroom" today from 11:00 to 12:00 for 10 people as "Board meeting"
    And Bo tries to approve "Board meeting"
    Then "Board meeting" still waits for approval

  Scenario: A rejected booking keeps the reason and frees the slot
    When Cy books "Aurora boardroom" today from 11:00 to 12:00 for 10 people as "Board meeting"
    And Fran rejects "Board meeting" because "Reserved for the audit"
    Then "Board meeting" is rejected with the reason "Reserved for the audit"
    And Cy is told the booking was rejected
    And "Aurora boardroom" is free again today from 11:00 to 12:00
