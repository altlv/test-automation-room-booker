@bdd @dates
Feature: Dates are written day first
  People at the office write dates as day/month/year. Every date field shows and accepts that order,
  DD/MM/YYYY, whatever language the browser is set to, so "05/01/2027" is always Tuesday 5 January.
  Requirements: VIEW-15.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Ada sees today written day first
    When Ada opens Find a room
    Then the date field shows "04/01/2027"

  Scenario: Ada types only the digits and the slashes are filled in
    When Ada types "05012027" into the date on Find a room
    Then the date field shows "05/01/2027"

  Scenario: The day Ada types is the day that gets booked
    When Ada books the first free room from Find a room on "05/01/2027" as "Day-first planning"
    Then "Day-first planning" is booked for 2027-01-05

  Scenario Outline: A date written another way is refused
    When Ada searches Find a room for "<typed>"
    Then Ada is asked to write the date as DD/MM/YYYY
    And no rooms were looked up for it

    Examples:
      | typed      | why                 |
      | 05/Jan/27  | letters in it       |
      | 01/13/2027 | month first         |
      | 31/02/2027 | a day that is not   |
      | 5/1/2027   | without zeros       |
