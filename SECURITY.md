# Security

This repository is a **test automation demo**: an app built to be tested, with fictional data. It is hardened as if
it were a real product (see below), but it is not meant to hold real data or be reachable from the internet.

## Use it safely

- **Run it on your own machine.** By default it listens on `127.0.0.1` only. Keep it that way, or put it behind
  your own network controls.
- **The demo accounts are public.** Every seeded password is `<username>-demo-pass` and is printed on the sign-in
  page. Anyone who can reach the app can sign in as an admin.
- **Never turn on the test API where others can reach it.** `ENABLE_TEST_API=1` adds endpoints that sign anyone in
  without a password, move the clock, reset all data and read every notification. The app refuses to start with it
  unless it listens on a loopback address, and the container image never turns it on.
- **One process per database.** Running several servers on the same `DATA_DIR` is not supported.
- **No real data.** Don't put real names, bookings or messages in it. There is no real identity provider, email or
  calendar integration.

- **In GitHub Codespaces, keep port 8765 private.** The one-click start turns the test API on, because the exercises need
  it. The port is private to you unless you change its visibility; don't.

## What is hardened anyway

The app is a practice target for security testing too, so it follows the OWASP API Security Top 10 and the
relevant parts of the OWASP Top 10. Among other things:

- strict Content Security Policy, no framing, HttpOnly SameSite session cookies, CSRF tokens on writes
- a Host allow-list against DNS rebinding, request size limits, rate limiting, account lockout
- 404 for records you may not know exist, error messages that never repeat input, an append-only audit log

How each item is met and which test proves it: the OWASP mapping in
[room-booking/REQUIREMENTS.md](room-booking/REQUIREMENTS.md) and the security tests in
[room-booking/tests/test_owasp.py](room-booking/tests/test_owasp.py) and
[room-booking/e2e/tests/security.spec.ts](room-booking/e2e/tests/security.spec.ts). OWASP ZAP attacks the running
app every night ([room-booking/scripts/zap_scan.py](room-booking/scripts/zap_scan.py)). What isn't tested is listed in [room-booking/TEST-STRATEGY.md](room-booking/TEST-STRATEGY.md).

## Reporting a problem

Finding weaknesses in the app is welcome: it's what the app is for. For a weakness in the app's own design, open
an issue, ideally with a failing test.

If you find something that could harm people who use this repository, such as a leaked secret, a dependency
with a known vulnerability, or something in the CI setup, please don't open a public issue. Use GitHub's
**Report a vulnerability** button on this repository's Security tab instead.
