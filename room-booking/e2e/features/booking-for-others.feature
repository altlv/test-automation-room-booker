@bdd @booking
Feature: Booking for someone else
  An assistant books for the people who chose them, and a facility admin for anyone. The meeting belongs to the person
  it is for. That person always hears who acted, and what they kept private stays private.
  Requirements: BR-14, BR-17, AUTH-06, NOTIF-01.

  Background:
    Given it is Monday 4 January 2027, 08:00 at Harbour HQ

  Scenario: Cy books for Ada, and she hears that it was Cy
    When Cy books "Cedar" for Ada today from 10:00 to 11:00 as "Board prep"
    Then "Board prep" belongs to Ada
    And Ada hears about "Board prep" and that it was "Cy Okafor"

  Scenario: A colleague nobody chose cannot fill Ada's calendar
    When Bo books "Cedar" for Ada today from 10:00 to 11:00 as "Surprise"
    Then the booking is refused with reason "FORBIDDEN"
    And Ada has no bookings

  Scenario: An auditor only reads, so nobody books for one
    When Fran books "Cedar" for Aud today from 10:00 to 11:00 as "Audit"
    Then the booking is refused with reason "UNKNOWN_USER"

  Scenario: Ada and Bo both hear that Bo may book for her from now on
    When Fran makes Bo an assistant and lets Bo book for Ada
    Then Ada hears that "Bo Marsh may now book, change and cancel for you"
    And Bo hears that "You may now book, change and cancel for Ada Lindqvist"

  Scenario: What a booking was called while it was private stays private
    Given Cy has booked "Cedar" for Ada today from 10:00 to 11:00 as "Oncology"
    When Cy makes "Oncology" private, and later public as "Blocked"
    Then Bo reads "Blocked" but not what it was called while private, "Job interview"
