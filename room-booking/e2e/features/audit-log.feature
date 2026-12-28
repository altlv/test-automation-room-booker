@bdd @facilities
Feature: Finding things in the audit log
  Everything that changes is written down. To find something, the log can be narrowed to one kind of event.
  Requirements: AUD-01, AUD-03, AUD-05.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ
    And Ada books "Cedar" today from 09:00 to 10:00 for 2 people as "Planning"
    And Fran sets "horizonDays" to 90
    And somebody tries to sign in as Ada with a wrong password

  Scenario Outline: One kind of event shows only that kind
    When Aud looks up "<kind>" in the audit log
    Then Aud finds "<event>" and nothing of another kind

    Examples:
      | kind              | event                 |
      | Bookings          | Booking created       |
      | Booking rules     | Booking rules changed |
      | Sign-in and keys  | Sign-in failed        |

  Scenario: Kind and person together
    When Aud looks up "Bookings" by "U-BO" in the audit log
    Then Aud finds nothing
