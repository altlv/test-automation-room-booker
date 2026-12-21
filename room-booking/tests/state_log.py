"""Records which status changes the pytest run made, for scripts/coverage_report.py (state-transition coverage).

The `settings` fixture calls install() on each test's fresh database. SQLite triggers write every status a record is
created with, and every change of status, into a log table. collect() reads that table when the test ends. Each pytest
process (xdist worker) writes what it saw to reports/coverage/state-seen-<worker>.json.

The triggers see the stored data, not the code path, so a status change counts however it happened: through the API,
a background job or a direct UPDATE. A test that resets the database (for example through the test-reset endpoint)
drops the triggers, so status changes after its reset are not counted.
"""
import json
from pathlib import Path
import sqlite3

# Entity name -> table. Each table has an `id` and a `status` column.
TABLES = {'booking': 'bookings', 'waitlist': 'waitlist', 'support': 'support_requests', 'workshop': 'reservations'}
LOG = '_coverage_state_log'
SEEN = set()        # (entity, from_status or '(new)', to_status)


def install(db_path):
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(f'CREATE TABLE IF NOT EXISTS {LOG} (entity TEXT, old TEXT, new TEXT)')
        for entity, table in TABLES.items():
            connection.execute(f"CREATE TRIGGER IF NOT EXISTS _cov_{table}_ins AFTER INSERT ON {table} "
                               f"BEGIN INSERT INTO {LOG} VALUES ('{entity}', '(new)', NEW.status); END")
            connection.execute(f"CREATE TRIGGER IF NOT EXISTS _cov_{table}_upd AFTER UPDATE OF status ON {table} "
                               f"WHEN OLD.status IS NOT NEW.status "
                               f"BEGIN INSERT INTO {LOG} VALUES ('{entity}', OLD.status, NEW.status); END")
        connection.commit()
    finally:
        connection.close()


def collect(db_path):
    if not Path(db_path).exists():
        return
    connection = sqlite3.connect(db_path)
    try:
        SEEN.update(connection.execute(f'SELECT DISTINCT entity, old, new FROM {LOG}').fetchall())
    except sqlite3.OperationalError:        # the test reset the database: no log table any more
        pass
    finally:
        connection.close()


def write_seen(directory, worker):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f'state-seen-{worker}.json').write_text(json.dumps(sorted(SEEN)), encoding='utf-8')
