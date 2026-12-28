@bdd @users
Feature: When somebody leaves
  Deactivating an account ends what the person held. Coming back does not bring it back.
  Requirements: AUTH-06, AUTH-07.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Their access ends for good
    When Fran deactivates "Bo"
    Then the API key "Bo" had no longer works
    When Fran reactivates "Bo"
    Then the API key "Bo" had no longer works

  Scenario: Meetings go on without them
    Given Ada has a meeting tomorrow and invites "Bo"
    When Fran deactivates "Bo"
    Then nobody is invited to Ada's meeting any more
    And Ada is told that "Bo Marsh" is no longer invited

  Scenario: An assistant no longer books for others
    Given Cy books for Ada
    When Fran deactivates "Cy"
    And Fran reactivates "Cy"
    Then Cy can no longer book for Ada
