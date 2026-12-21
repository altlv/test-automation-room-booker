# Tools kept from the hackathon kit

`verify.py` (with its helper `snapshot.py` and its default field map `adapter.example.json`) is the Agile Testing Days 2026 Completion Theater Hackathon verifier,
copied unchanged from the kit. It starts the app as a real process, checks the Session Seat Desk acceptance criteria
AC-02 to AC-08 (including a restart and race batches of concurrent requests), and confirms the source was not changed
by the run. `room-booking/tests/test_process.py` runs it, and so can you:

```sh
cd room-booking
../.venv/bin/python ../tools/verify.py --source . --adapter adapter.json --evidence ../evidence
```

AC-01 (the UI) is a manual check in the kit, so the verifier always reports it as NOT RUN.
