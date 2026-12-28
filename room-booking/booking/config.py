"""Settings from environment variables, and the application clock."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import threading
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DEFAULT_TZ = 'Europe/Berlin'
LOOPBACK = {'127.0.0.1', 'localhost', '::1'}


def parse_instant(value, default_tz=DEFAULT_TZ):
    """ISO date-time; without an offset it is read as wall-clock time in default_tz. Returns aware UTC."""
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(default_tz))
    return moment.astimezone(timezone.utc).replace(second=0, microsecond=0)


class Clock:
    """The application clock (TEST-01). Frozen when `fixed` is set, otherwise real time plus `offset`."""

    def __init__(self, fixed=None):
        self.lock = threading.Lock()
        self.fixed = fixed
        self.offset = timedelta()

    def now(self):
        with self.lock:
            if self.fixed is not None:
                return self.fixed
            return (datetime.now(timezone.utc) + self.offset).replace(second=0, microsecond=0)

    def local(self, tz):
        """Naive wall-clock time in a building's zone, for comparisons with booking times."""
        return self.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None)

    def set(self, moment):
        with self.lock:
            self.fixed = moment

    def advance(self, minutes):
        with self.lock:
            if self.fixed is not None:
                self.fixed += timedelta(minutes=minutes)
            else:
                self.offset += timedelta(minutes=minutes)

    def unfreeze(self):
        with self.lock:
            self.fixed = None
            self.offset = timedelta()

    @property
    def frozen(self):
        return self.fixed is not None


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: BASE / '.state')
    host: str = '127.0.0.1'
    port: int = 8765
    clock: Clock = field(default_factory=Clock)
    enable_test_api: bool = False       # ENABLE_TEST_API=1: /test/* endpoints, no rate limit
    workshop_open_api: bool = True      # WORKSHOP_OPEN_API=0: workshop endpoints need sign-in too (WS-03)
    deterministic_ids: bool = False     # DETERMINISTIC_IDS=1: BK-000001 ... (TEST-09)
    run_scheduler: bool = True          # background job loop; tests trigger jobs explicitly
    scheduler_interval_seconds: int = 30
    slot_minutes: int = 15
    max_duration_minutes: int = 14 * 60 + 30      # the whole day, 07:00-21:30 (ROOM-07)
    horizon_days: int = 60
    session_idle_hours: int = 8
    lockout_attempts: int = 5
    lockout_minutes: int = 15
    rate_limit_per_minute: int = 120
    quota_active_bookings: int = 10
    quota_daily_minutes: int = 14 * 60 + 30       # one whole day (BR-15)
    approval_attendee_threshold: int = 12
    password_iterations: int = 600_000
    log_requests: bool = True
    allowed_hosts: tuple = ('127.0.0.1', 'localhost', '[::1]')   # DNS-rebinding guard (SEC-API8)
    max_body_bytes: int = 64 * 1024

    @property
    def db_path(self):
        return self.data_dir / 'booking.db'

    @property
    def is_loopback(self):
        return self.host in LOOPBACK


def _flag(name, default=False):
    value = os.environ.get(name)
    return default if value is None else value == '1'


def load_settings():
    fixed = None
    if os.environ.get('APP_NOW'):
        try:
            fixed = parse_instant(os.environ['APP_NOW'])
        except ValueError as exc:
            raise SystemExit(f"APP_NOW must be an ISO date-time such as 2027-01-04T09:00, got {os.environ['APP_NOW']!r}") from exc
    return Settings(
        data_dir=Path(os.environ.get('DATA_DIR', str(BASE / '.state'))).resolve(),
        host=os.environ.get('HOST', '127.0.0.1'),
        port=int(os.environ.get('PORT', '8765')),
        clock=Clock(fixed),
        enable_test_api=_flag('ENABLE_TEST_API'),
        workshop_open_api=_flag('WORKSHOP_OPEN_API', True),
        deterministic_ids=_flag('DETERMINISTIC_IDS'),
        run_scheduler=_flag('RUN_SCHEDULER', True),
        log_requests=_flag('LOG_REQUESTS', True),
        allowed_hosts=tuple(h.strip() for h in os.environ.get('ALLOWED_HOSTS', '127.0.0.1,localhost,[::1]').split(',') if h.strip()),
    )
