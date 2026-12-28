@bdd @waitlist
Feature: The facility team manages the waitlist
  An entry says which room, which date and time, and who to contact. When the slot becomes free, the contact person of
  the first entry gets the offer.
  Requirements: BR-22, BR-25.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Cy has booked "Cedar" today from 10:00 to 11:00
    And Bo waits for "Cedar" today from 10:00 to 11:00

  Scenario: The team sees who waits for what
    Then the waitlist shows "Cedar" on 2027-01-04 from 10:00 to 11:00 for "Bo Marsh"

  Scenario: The contact person changes, and so does the offer
    When Fran makes "Ada" the contact person instead of "Bo"
    And the booking of "Cedar" is cancelled
    Then Ada is offered "Cedar"
    And Bo is not offered "Cedar"

  Scenario: An entry the team removes gets no offer
    When Fran takes "Bo" off the waitlist
    Then Bo is told about it
    When the booking of "Cedar" is cancelled
    Then Bo is not offered "Cedar"
