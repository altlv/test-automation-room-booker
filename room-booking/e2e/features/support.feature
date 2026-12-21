@bdd @support
Feature: Asking the facility team for help
  Anyone who is signed in can write to the facility team and follow the answer in the app. Facility admins answer
  from a support inbox. A conversation is private to the person who wrote and the team, and is never deleted:
  closing it is a status.
  Requirements: SUP-01 to SUP-08.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Ada reports a broken projector and the team answers
    When Ada writes to the facility team about "Cedar": "Projector flickers"
    Then Fran is told about "Projector flickers"
    And Fran sees "Projector flickers" in the support inbox, waiting for the team
    When Fran answers "Projector flickers" with "A technician comes at 11:00."
    Then Ada sees "Projector flickers" as answered, with the reply "A technician comes at 11:00."
    And Ada is told the team answered "Projector flickers"

  Scenario: A closed request takes no more messages
    Given Ada has asked the facility team about "Wifi in Atlas"
    And Fran has closed "Wifi in Atlas" noting "Router restarted."
    When Ada adds "Still slow." to "Wifi in Atlas"
    Then the message is refused because the request is closed
    And "Wifi in Atlas" still has 1 message

  Scenario: Other people cannot read Ada's request
    Given Ada has asked the facility team about "Private matter"
    When Bo looks for "Private matter"
    Then Bo is told there is no such request

  Scenario: The support inbox hides closed requests until asked
    Given Ada has asked the facility team about "Old question"
    And Bo has asked the facility team about "New question"
    And Fran has closed "Old question" noting "Answered by phone."
    When Fran opens the support inbox
    Then Fran sees only "New question" and is told 1 closed request is hidden
    When Fran shows closed requests
    Then Fran sees "New question" and "Old question"

  Scenario Outline: A request needs a topic, a subject and a message
    When Ada sends a support request with <problem>
    Then the request is refused because of the <field>
    And the facility team has no requests

    Examples:
      | problem                     | field   |
      | no subject                  | subject |
      | a subject of 121 characters | subject |
      | an empty message            | message |
      | the topic "PRAISE"          | topic   |

  Scenario: Six new requests within an hour are too many
    Given Ada has asked the facility team 5 times since 08:00
    When Ada sends another support request
    Then Ada is asked to wait before writing again
    And the facility team has 5 requests
