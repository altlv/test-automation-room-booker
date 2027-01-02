"""SQLite storage. Every write runs under one process lock and BEGIN IMMEDIATE, so
check-then-insert rules (capacity, overlap, quota, idempotency) cannot interleave (NFR-01)."""
from contextlib import closing, contextmanager
import json
import sqlite3
import threading
import uuid

from .config import BASE
from .errors import AppError

MARKER = 'room-booking-disposable-fixture-v1'
SCHEMA_VERSION = '12'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS id_counters (prefix TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS buildings (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL, time_zone TEXT NOT NULL, opening_hours TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS floors (
  building_id TEXT NOT NULL REFERENCES buildings(id), id INTEGER NOT NULL, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (building_id, id));
CREATE TABLE IF NOT EXISTS rooms (
  id TEXT PRIMARY KEY, building_id TEXT NOT NULL REFERENCES buildings(id), name TEXT NOT NULL, floor INTEGER NOT NULL,
  capacity INTEGER NOT NULL CHECK (capacity > 0), equipment TEXT NOT NULL, accessibility TEXT NOT NULL,
  max_duration_min INTEGER, requires_approval INTEGER NOT NULL DEFAULT 0,
  buffer_min INTEGER NOT NULL DEFAULT 0, check_in_required INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1,
  size_m2 INTEGER, notes TEXT NOT NULL DEFAULT '', active_from TEXT, active_to TEXT, bookable INTEGER NOT NULL DEFAULT 1, off_from TEXT,
  CHECK ((off_from IS NULL) = (bookable = 1)),
  FOREIGN KEY (building_id, floor) REFERENCES floors(building_id, id));
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('employee','assistant','admin','auditor')),
  active INTEGER NOT NULL DEFAULT 1, password_hash TEXT NOT NULL, feed_token TEXT UNIQUE,
  created_at TEXT NOT NULL, deactivated_at TEXT, anonymized INTEGER NOT NULL DEFAULT 0, permissions TEXT NOT NULL DEFAULT '[]', last_sign_in TEXT);
CREATE TABLE IF NOT EXISTS configuration (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS delegations (
  principal_id TEXT NOT NULL REFERENCES users(id), assistant_id TEXT NOT NULL REFERENCES users(id),
  PRIMARY KEY (principal_id, assistant_id));
CREATE TABLE IF NOT EXISTS auth_sessions (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), csrf TEXT NOT NULL, created_at TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS api_tokens (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL, last_used_at TEXT, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS login_failures (username TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bookings (
  id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id),
  organizer_id TEXT NOT NULL REFERENCES users(id), created_by TEXT NOT NULL, requested_by TEXT,
  title TEXT NOT NULL, private INTEGER NOT NULL DEFAULT 0, attendee_count INTEGER NOT NULL,
  date TEXT NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL, original_end_min INTEGER,
  request_key TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','active','checked_in','cancelled','released','rejected')),
  version INTEGER NOT NULL DEFAULT 1, series_id TEXT, cancel_reason TEXT, cancel_note TEXT,
  reminder_sent INTEGER NOT NULL DEFAULT 0, anonymized INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, cancelled_at TEXT, checked_in_at TEXT, released_at TEXT,
  decided_by TEXT, decided_at TEXT,
  CHECK (start_min < end_min));
CREATE INDEX IF NOT EXISTS bookings_room_day ON bookings(room_id, date, status);
CREATE INDEX IF NOT EXISTS bookings_organizer ON bookings(organizer_id, date);
CREATE TABLE IF NOT EXISTS booking_attendees (
  booking_id TEXT NOT NULL REFERENCES bookings(id), user_id TEXT NOT NULL REFERENCES users(id), PRIMARY KEY (booking_id, user_id));
CREATE TABLE IF NOT EXISTS series (
  id TEXT PRIMARY KEY, organizer_id TEXT NOT NULL, created_by TEXT NOT NULL, request_key TEXT NOT NULL UNIQUE,
  fingerprint TEXT NOT NULL, rule TEXT NOT NULL, mode TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS closures (
  id TEXT PRIMARY KEY, building_id TEXT NOT NULL REFERENCES buildings(id), name TEXT NOT NULL, date TEXT NOT NULL,
  start_min INTEGER, end_min INTEGER, created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS maintenance (
  id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id), date TEXT NOT NULL, start_min INTEGER NOT NULL,
  end_min INTEGER NOT NULL, reason TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS waitlist (
  id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id), user_id TEXT NOT NULL REFERENCES users(id),
  date TEXT NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('waiting','offered','claimed','expired','left')),
  seq INTEGER NOT NULL, offered_until TEXT, booking_id TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY, recipient_id TEXT NOT NULL REFERENCES users(id), type TEXT NOT NULL, booking_id TEXT,
  subject TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT, support_request_id TEXT);
CREATE INDEX IF NOT EXISTS notifications_recipient ON notifications(recipient_id, read_at);
CREATE TABLE IF NOT EXISTS notification_prefs (
  user_id TEXT NOT NULL REFERENCES users(id), type TEXT NOT NULL, enabled INTEGER NOT NULL, PRIMARY KEY (user_id, type));
CREATE TABLE IF NOT EXISTS audit (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  entity TEXT NOT NULL, entity_id TEXT, before TEXT, after TEXT, via TEXT, request_id TEXT);
CREATE TABLE IF NOT EXISTS support_requests (
  id TEXT PRIMARY KEY, requester_id TEXT NOT NULL REFERENCES users(id),
  topic TEXT NOT NULL CHECK (topic IN ('BOOKING','ROOM','ACCOUNT','OTHER')), subject TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open','answered','closed')), booking_id TEXT, room_id TEXT,
  request_key TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL, resolution TEXT, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, closed_at TEXT, closed_by TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS support_requests_requester ON support_requests(requester_id, created_at);
CREATE TABLE IF NOT EXISTS support_messages (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
  request_id TEXT NOT NULL REFERENCES support_requests(id), author_id TEXT NOT NULL REFERENCES users(id),
  from_admin INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, capacity INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reservations (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
  attendee_alias TEXT NOT NULL, request_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('active','cancelled')), created_at TEXT NOT NULL);
'''

TABLES = ['support_messages', 'support_requests', 'audit', 'notification_prefs', 'notifications', 'waitlist', 'maintenance', 'closures', 'booking_attendees',
          'bookings', 'series', 'login_failures', 'api_tokens', 'auth_sessions', 'delegations', 'users', 'rooms',
          'floors', 'buildings', 'configuration', 'reservations', 'sessions', 'id_counters', 'meta']


class StorageUnavailable(AppError):
    def __init__(self, detail):
        super().__init__(503, 'STORAGE_UNAVAILABLE', 'The database is unavailable; nothing was changed', [{'reason': detail}])


class Store:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()

    def connect(self):
        try:
            connection = sqlite3.connect(self.settings.db_path, timeout=10, isolation_level=None, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys = ON')
            return connection
        except sqlite3.Error as exc:
            raise StorageUnavailable(str(exc)) from exc

    @contextmanager
    def read(self):
        with closing(self.connect()) as connection:
            try:
                yield connection
            except sqlite3.Error as exc:
                raise StorageUnavailable(str(exc)) from exc

    @contextmanager
    def write(self):
        with self.lock, closing(self.connect()) as connection:
            try:
                connection.execute('BEGIN IMMEDIATE')
            except sqlite3.Error as exc:
                raise StorageUnavailable(str(exc)) from exc
            try:
                yield connection
            except sqlite3.Error as exc:
                connection.execute('ROLLBACK')
                raise StorageUnavailable(str(exc)) from exc
            except BaseException:
                connection.execute('ROLLBACK')
                raise
            connection.execute('COMMIT')

    def exists(self):
        return self.settings.db_path.exists()

    def schema_version(self):
        try:
            with self.read() as connection:
                row = connection.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
                return row['value'] if row else None
        except AppError:
            return None

    def check(self):
        with self.read() as connection:
            connection.execute('SELECT 1 FROM meta LIMIT 1').fetchone()

    def reset(self, profile='empty'):
        """Recreate the fixture. Refuses any database this app did not create."""
        from .seeds import PROFILES, load_base
        if profile not in PROFILES:
            raise AppError(400, 'UNKNOWN_PROFILE', f"Seed profile must be one of: {', '.join(PROFILES)}")
        data = self.settings.data_dir
        marker = data / '.fixture-owner'
        if self.exists() and (not marker.exists() or marker.read_text() != MARKER):
            raise RuntimeError('Refusing to reset an unmarked database. Choose a new DATA_DIR.')
        data.mkdir(parents=True, exist_ok=True)
        marker.write_text(MARKER)
        with self.write() as connection:
            for table in TABLES:
                connection.execute(f'DROP TABLE IF EXISTS {table}')
        with self.read() as connection:
            # In one transaction: otherwise every table and index is its own write to disk, which took so long on a slow
            # Windows machine that a reset ran into the hackathon verifier's 20-second limit.
            connection.executescript(f'BEGIN IMMEDIATE;\n{SCHEMA}\nCOMMIT;')
        with self.write() as connection:
            connection.execute("INSERT INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
            load_base(connection, self.settings)
            PROFILES[profile](connection, self.settings)


def new_id(connection, prefix, settings):
    """Random IDs normally; sequential per prefix with DETERMINISTIC_IDS=1 (TEST-09)."""
    if settings.deterministic_ids:
        connection.execute('INSERT INTO id_counters VALUES (?, 1) ON CONFLICT(prefix) DO UPDATE SET value = value + 1', (prefix,))
        value = connection.execute('SELECT value FROM id_counters WHERE prefix = ?', (prefix,)).fetchone()[0]
        return f'{prefix}-{value:06d}'
    return f'{prefix}-{uuid.uuid4().hex[:12]}'


def load_seed():
    return json.loads((BASE / 'seed.json').read_text(encoding='utf-8'))
