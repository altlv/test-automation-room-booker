"""Start or reset the Room Booking demo.

  python run.py --reset                     fresh fixture: buildings, rooms, users, holidays, workshop sessions, no bookings
  python run.py --reset --profile demo      ... plus a seed profile: demo, busy-week or edge-cases (--demo = --profile demo)
  python run.py                             serve on $HOST:$PORT (default 127.0.0.1:8765) using $DATA_DIR (never resets)
                                            PORT=0 takes any free port; the printed address says which
"""
import argparse
import sys

import uvicorn

from booking.api import create_app
from booking.config import load_settings
from booking.db import SCHEMA_VERSION, Store
from booking.seeds import PROFILES


class Server(uvicorn.Server):
    """Prints the address only once it is listening, with the real port, so whoever reads it reaches this server."""

    def __init__(self, config, db_path):
        super().__init__(config)
        self.db_path = db_path

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            port = self.servers[0].sockets[0].getsockname()[1]
            print(f'Room Booking on http://{self.config.host}:{port}  (API docs: /docs, state: {self.db_path})', flush=True)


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
    config = uvicorn.Config(create_app(settings), host=settings.host, port=settings.port, log_level='warning', server_header=False)
    server = Server(config, settings.db_path)
    try:
        server.run()
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop it
    if not server.started:
        return 1


if __name__ == '__main__':
    sys.exit(main())
