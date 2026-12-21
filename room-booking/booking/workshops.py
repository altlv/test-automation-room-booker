"""Session Seat Desk: the original hackathon PRD (rules version 1.1), kept API-compatible."""
import uuid

from .errors import conflict, not_found, validation
from .timeutil import iso_utc


def reservation_json(row):
    return {'id': row['id'], 'sessionId': row['session_id'], 'attendeeAlias': row['attendee_alias'],
            'requestKey': row['request_key'], 'status': row['status'], 'createdAt': row['created_at']}


class WorkshopService:
    def __init__(self, store, clock):
        # API-07 (finding E-16): createdAt is UTC with its offset and comes from the app clock, so APP_NOW applies here too.
        self.store, self.clock = store, clock

    def sessions(self):
        with self.store.read() as connection:
            rows = connection.execute('''
                SELECT s.id, s.title, s.capacity,
                       (SELECT COUNT(*) FROM reservations r WHERE r.session_id = s.id AND r.status = 'active') AS active
                FROM sessions s ORDER BY s.id''').fetchall()
        return [{'id': r['id'], 'title': r['title'], 'capacity': r['capacity'], 'activeCount': r['active'],
                 'remainingSeats': r['capacity'] - r['active']} for r in rows]

    def get(self, reservation_id, connection=None):
        if connection is None:
            with self.store.read() as connection:
                return self.get(reservation_id, connection)
        row = connection.execute('SELECT * FROM reservations WHERE id = ?', (reservation_id,)).fetchone()
        if row is None:
            raise not_found('RESERVATION_NOT_FOUND', 'Reservation not found')
        return reservation_json(row)

    def reserve(self, payload):
        key = payload.get('requestKey')
        if not isinstance(key, str) or not key:
            raise validation('requestKey is required and must be a non-empty string', 'requestKey')
        session_id = payload.get('sessionId')
        if not isinstance(session_id, str) or not session_id:
            raise validation('sessionId is required', 'sessionId')
        alias = payload.get('attendeeAlias')
        if not isinstance(alias, str) or not alias.strip():
            raise validation('attendeeAlias is required and must not be blank', 'attendeeAlias')
        alias = alias.strip()
        with self.store.write() as connection:
            existing = connection.execute('SELECT * FROM reservations WHERE request_key = ?', (key,)).fetchone()
            if existing is not None:
                if existing['session_id'] != session_id or existing['attendee_alias'] != alias:
                    raise conflict('IDEMPOTENCY_KEY_REUSED', 'This requestKey was already used for a different reservation')
                return reservation_json(existing), False
            session = connection.execute('SELECT * FROM sessions WHERE id = ?', (session_id,)).fetchone()
            if session is None:
                raise not_found('SESSION_NOT_FOUND', 'Unknown session')
            active = connection.execute("SELECT COUNT(*) FROM reservations WHERE session_id = ? AND status = 'active'",
                                        (session_id,)).fetchone()[0]
            if active >= session['capacity']:
                raise conflict('CAPACITY_FULL', 'No remaining seats in this session')
            reservation_id = 'RS-' + uuid.uuid4().hex[:12]
            connection.execute('INSERT INTO reservations VALUES (?,?,?,?,?,?)',
                               (reservation_id, session_id, alias, key, 'active', iso_utc(self.clock.now())))
            return self.get(reservation_id, connection), True

    def cancel(self, reservation_id):
        with self.store.write() as connection:
            self.get(reservation_id, connection)
            connection.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
            return self.get(reservation_id, connection)
