@bdd @users
Feature: Looking after accounts
  Facility admins look after everyone's account, each other's too. There is always at least one of them.
  Requirements: AUTH-09.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: An admin makes a second one
    When Fran makes "Bo" a "admin"
    Then Bo may give someone else rights
    When Fran makes "Bo" a "employee"
    Then Bo may not give someone else rights

  Scenario: Nobody ends their own admin role
    Then Fran cannot make themself an employee

  Scenario: A new password locks out whoever had the old one
    Given Ada is signed in with an API key
    When Fran gives "Ada" the new password "quite-new-pass"
    Then the API key "Ada" had no longer works
    And Ada can sign in with "quite-new-pass" but not with "ada-demo-pass"
