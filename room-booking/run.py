"""Start or reset the Room Booking demo.

  python run.py --reset                     fresh fixture: buildings, rooms, users, holidays, workshop sessions, no bookings
  python run.py --reset --profile demo      ... plus a seed profile: demo, busy-week or edge-cases (--demo = --profile demo)
  python run.py                             serve on $HOST:$PORT (default 127.0.0.1:8765) using $DATA_DIR (never resets)
"""
import argparse
import sys

import uvicorn

from booking.api import create_app
from booking.config import load_settings
from booking.db import SCHEMA_VERSION, Store
from booking.seeds import PROFILES


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--reset', action='store_true', help='Reset only the marked fixture in DATA_DIR, then exit')
    parser.add_argument('--profile', choices=sorted(PROFILES), help='With --reset: seed profile to load')
    parser.add_argument('--demo', action='store_true', help='Shorthand for --profile demo')
    args = parser.parse_args()
    settings = load_settings()
    store = Store(settings)
    if args.reset:
        try:
            store.reset('demo' if args.demo else args.profile or 'empty')
        except RuntimeError as exc:
            parser.exit(1, f'ERROR: {exc}\n')
        print('Reset fixture:', settings.db_path)
        return
    if args.demo or args.profile:
        parser.error('--demo and --profile only work together with --reset')
    if not store.exists():
        parser.error(f'No database at {settings.db_path}. Run with --reset first, using the same DATA_DIR.')
    if store.schema_version() != SCHEMA_VERSION:
        parser.error(f'The database at {settings.db_path} has an older schema. Run with --reset (fixture data only).')
    if settings.enable_test_api and not settings.is_loopback:
        parser.error('ENABLE_TEST_API=1 is refused unless HOST is 127.0.0.1, localhost or ::1')
    print(f'Room Booking on http://{settings.host}:{settings.port}  (API docs: /docs, state: {settings.db_path})', flush=True)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level='warning', server_header=False)


if __name__ == '__main__':
    sys.exit(main())
