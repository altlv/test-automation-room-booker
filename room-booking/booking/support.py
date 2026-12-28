"""Help and support messages (SUP-01..09): people write to the facility team; admins answer from an inbox.

Requests are never deleted: closing is a status. Only the requester and facility admins can see a request; for anyone
else it answers 404 exactly like a missing one (API-09). Notifications and the audit log never carry message text."""
from datetime import datetime, timedelta
import hashlib
import json

from . import audit
from .bookings import attendee_ids, parse_version
from .db import new_id
from .errors import AppError, conflict, not_found, unknown_fields, validation
from .model import holders
from .notifications import notify
from .paging import page
from .timeutil import iso_utc

TOPICS = ('BOOKING', 'ROOM', 'ACCOUNT', 'OTHER')
STATUSES = ('open', 'answered', 'closed')
SUBJECT_MAX, MESSAGE_MAX, RESOLUTION_MAX, KEY_MAX = 120, 4000, 1000, 128
HOURLY_LIMIT = 5
CREATE_FIELDS = {'topic', 'subject', 'message', 'bookingId', 'roomId', 'requestKey'}


def _text(value, field, limit, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise validation(f'{field} is required and must be text', field)
    if len(value) > limit:
        raise validation(f'{field} must be at most {limit} characters', field)
    if any(ord(c) < 32 and c not in '\n\r\t' for c in value):
        raise validation(f'{field} cannot contain control characters', field)
    return value


def _not_found():
    return not_found('SUPPORT_REQUEST_NOT_FOUND', 'Support request not found')


def _names(connection, ids):
    ids = [i for i in dict.fromkeys(ids) if i]
    return {r['id']: r['display_name'] for r in connection.execute(
        f"SELECT id, display_name FROM users WHERE id IN ({','.join('?' * len(ids))})", ids)}


def request_json(connection, row, with_messages=True):
    messages = connection.execute('SELECT * FROM support_messages WHERE request_id = ? ORDER BY created_at, seq',
                                  (row['id'],)).fetchall()
    names = _names(connection, [row['requester_id'], row['closed_by'], *(m['author_id'] for m in messages)])
    room = connection.execute('SELECT name FROM rooms WHERE id = ?', (row['room_id'],)).fetchone() if row['room_id'] else None
    data = {'id': row['id'], 'requesterId': row['requester_id'], 'requesterName': names.get(row['requester_id']),
            'topic': row['topic'], 'subject': row['subject'], 'status': row['status'],
            'bookingId': row['booking_id'], 'roomId': row['room_id'], 'roomName': room['name'] if room else None,
            'resolution': row['resolution'], 'createdAt': row['created_at'], 'updatedAt': row['updated_at'],
            'closedAt': row['closed_at'], 'closedBy': row['closed_by'], 'requestKey': row['request_key'], 'version': row['version'],
            'messageCount': len(messages),
            'lastFromAdmin': bool(messages[-1]['from_admin']) if messages else False}
    if with_messages:
        data['messages'] = [{'id': m['id'], 'authorId': m['author_id'], 'authorName': names.get(m['author_id']),
                             'fromAdmin': bool(m['from_admin']), 'body': m['body'], 'createdAt': m['created_at']}
                            for m in messages]
    return data


class SupportService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    # ---------- helpers ----------
    def _visible(self, connection, actor, request_id):
        row = connection.execute('SELECT * FROM support_requests WHERE id = ?', (request_id,)).fetchone()
        if row is None or not (actor.may('support') or row['requester_id'] == actor.id):
            raise _not_found()                                                                    # SUP-02, API-09
        return row

    def _add_message(self, connection, actor, request_id, body):
        message_id = new_id(connection, 'SM', self.settings)
        connection.execute('INSERT INTO support_messages (id, request_id, author_id, from_admin, body, created_at) '
                           'VALUES (?,?,?,?,?,?)',
                           (message_id, request_id, actor.id, int(actor.may('support')), body, iso_utc(self.settings.clock.now())))
        return message_id

    def _audit(self, connection, actor, action, row, before=None):
        after = {'topic': row['topic'], 'status': row['status']}                                 # SUP-08: no text
        audit.record(connection, self.settings, actor, action, 'support', row['id'], before, after)

    # ---------- requester ----------
    def create(self, actor, payload):
        if not isinstance(payload, dict):
            raise validation('The request body must be a JSON object')
        unknown = set(payload) - CREATE_FIELDS
        if unknown:
            raise unknown_fields(unknown)
        topic = payload.get('topic')
        if topic not in TOPICS:
            raise validation(f"topic must be one of {', '.join(TOPICS)}", 'topic')
        subject = _text(payload.get('subject'), 'subject', SUBJECT_MAX).strip()
        message = _text(payload.get('message'), 'message', MESSAGE_MAX)
        key = _text(payload.get('requestKey'), 'requestKey', KEY_MAX)
        booking_id, room_id = payload.get('bookingId'), payload.get('roomId')
        if booking_id is not None and room_id is not None:
            raise validation('Name a booking or a room, not both', 'roomId')
        for value, field in ((booking_id, 'bookingId'), (room_id, 'roomId')):
            if value is not None and not isinstance(value, str):
                raise validation(f'{field} must be text', field)
        fingerprint = hashlib.sha256(json.dumps([topic, subject, message, booking_id, room_id]).encode()).hexdigest()
        with self.store.write() as connection:
            existing = connection.execute('SELECT * FROM support_requests WHERE request_key = ?', (key,)).fetchone()
            if existing is not None:                                                              # SUP-01 replay
                if existing['requester_id'] != actor.id or existing['fingerprint'] != fingerprint:
                    raise conflict('IDEMPOTENCY_KEY_REUSED', 'This requestKey was already used for a different request')
                return request_json(connection, existing), False
            if booking_id is not None:
                booking = connection.execute('SELECT * FROM bookings WHERE id = ?', (booking_id,)).fetchone()
                if booking is None or not (actor.can_read_all or actor.acts_for(booking['organizer_id'])
                                           or actor.id in attendee_ids(connection, booking_id)):
                    raise not_found('BOOKING_NOT_FOUND', 'Booking not found')
            if room_id is not None and connection.execute('SELECT 1 FROM rooms WHERE id = ?', (room_id,)).fetchone() is None:
                raise not_found('ROOM_NOT_FOUND', 'Room not found')
            now = self.settings.clock.now()
            since = iso_utc(now - timedelta(hours=1))
            recent = connection.execute('SELECT created_at FROM support_requests WHERE requester_id = ? AND created_at > ? '
                                        'ORDER BY created_at', (actor.id, since)).fetchall()
            if len(recent) >= HOURLY_LIMIT:                                                       # SUP-04
                retry = int((datetime.fromisoformat(recent[0]['created_at']) + timedelta(hours=1) - now).total_seconds()) + 1
                raise AppError(429, 'SUPPORT_LIMIT', f'At most {HOURLY_LIMIT} new support requests an hour; add to an open one instead',
                               headers={'Retry-After': str(max(retry, 1))})
            request_id = new_id(connection, 'SR', self.settings)
            stamp = iso_utc(now)
            connection.execute('INSERT INTO support_requests (id, requester_id, topic, subject, status, booking_id, room_id, '
                               'request_key, fingerprint, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                               (request_id, actor.id, topic, subject, 'open', booking_id, room_id, key, fingerprint, stamp, stamp))
            self._add_message(connection, actor, request_id, message)
            row = connection.execute('SELECT * FROM support_requests WHERE id = ?', (request_id,)).fetchone()
            self._audit(connection, actor, 'SUPPORT_CREATED', row)
            notify(connection, self.settings, [a for a in holders(connection, 'support') if a != actor.id], 'SUPPORT_NEW', None,
                   f'Support request: {subject}', f'{actor.display_name} wrote to the facility team.',
                   support_request_id=request_id)                                                 # SUP-06
            return request_json(connection, row), True

    def mine(self, actor, limit=None, cursor=None):
        with self.store.read() as connection:
            rows = connection.execute('SELECT * FROM support_requests WHERE requester_id = ? ORDER BY updated_at DESC, id',
                                      (actor.id,)).fetchall()
            return page([request_json(connection, r, with_messages=False) for r in rows], limit, cursor, 'requests')

    def get(self, actor, request_id):
        with self.store.read() as connection:
            return request_json(connection, self._visible(connection, actor, request_id))

    def reply(self, actor, request_id, payload, if_match=None):
        if not isinstance(payload, dict):
            raise validation('The request body must be a JSON object')
        if set(payload) - {'message'}:
            raise unknown_fields(set(payload) - {'message'})
        message = _text(payload.get('message'), 'message', MESSAGE_MAX)
        with self.store.write() as connection:
            row = self._visible(connection, actor, request_id)
            if row['status'] == 'closed':                                                         # SUP-03
                raise conflict('SUPPORT_REQUEST_CLOSED', 'This request is closed; start a new one')
            self._unchanged(row, if_match)                                                        # SUP-10
            before = {'topic': row['topic'], 'status': row['status']}
            self._add_message(connection, actor, request_id, message)
            # An admin answering on someone else's request makes it "answered"; anything from the requester reopens it.
            status = 'answered' if actor.may('support') and actor.id != row['requester_id'] else 'open'
            connection.execute('UPDATE support_requests SET status = ?, updated_at = ?, version = version + 1 WHERE id = ?',
                               (status, iso_utc(self.settings.clock.now()), request_id))
            row = connection.execute('SELECT * FROM support_requests WHERE id = ?', (request_id,)).fetchone()
            self._audit(connection, actor, 'SUPPORT_REPLIED', row, before)
            if status == 'answered':
                notify(connection, self.settings, [row['requester_id']], 'SUPPORT_REPLY', None, f"Reply: {row['subject']}",
                       'The facility team answered your support request.', mandatory=True, support_request_id=request_id)
            else:
                notify(connection, self.settings, [a for a in holders(connection, 'support') if a != actor.id], 'SUPPORT_NEW', None,
                       f"Follow-up: {row['subject']}", f'{actor.display_name} added a message.', support_request_id=request_id)
            return request_json(connection, row)

    def close(self, actor, request_id, payload, if_match=None):
        payload = payload or {}
        if not isinstance(payload, dict):
            raise validation('The request body must be a JSON object')
        if set(payload) - {'resolution'}:
            raise unknown_fields(set(payload) - {'resolution'})
        resolution = _text(payload.get('resolution'), 'resolution', RESOLUTION_MAX, required=False)
        with self.store.write() as connection:
            row = self._visible(connection, actor, request_id)
            if row['status'] == 'closed':
                return request_json(connection, row)                                              # repeat changes nothing
            self._unchanged(row, if_match)                                                        # SUP-10
            before = {'topic': row['topic'], 'status': row['status']}
            now = iso_utc(self.settings.clock.now())
            connection.execute("UPDATE support_requests SET status = 'closed', resolution = ?, closed_at = ?, closed_by = ?, "
                               'updated_at = ?, version = version + 1 WHERE id = ?', (resolution, now, actor.id, now, request_id))
            row = connection.execute('SELECT * FROM support_requests WHERE id = ?', (request_id,)).fetchone()
            self._audit(connection, actor, 'SUPPORT_CLOSED', row, before)
            if actor.id != row['requester_id']:
                notify(connection, self.settings, [row['requester_id']], 'SUPPORT_REPLY', None, f"Closed: {row['subject']}",
                       'The facility team closed your support request.', mandatory=True, support_request_id=request_id)
            return request_json(connection, row)

    @staticmethod
    def _unchanged(row, if_match):
        """SUP-10: a reply or close sent from a stale view (If-Match with an older version) is refused, so a second
        admin never answers without seeing the first admin's answer. Without If-Match the write goes through."""
        expected = parse_version(if_match)
        if expected is not None and expected != row['version']:
            raise AppError(412, 'PRECONDITION_FAILED', 'The request was changed by someone else; reload it and try again',
                           [{'currentVersion': row['version']}])

    # ---------- facility admins ----------
    def reopen(self, actor, request_id):
        actor.require('support')
        with self.store.write() as connection:
            row = self._visible(connection, actor, request_id)
            if row['status'] != 'closed':
                return request_json(connection, row)
            now = iso_utc(self.settings.clock.now())
            connection.execute("UPDATE support_requests SET status = 'open', closed_at = NULL, closed_by = NULL, updated_at = ?, "
                               'version = version + 1 WHERE id = ?', (now, request_id))
            new = connection.execute('SELECT * FROM support_requests WHERE id = ?', (request_id,)).fetchone()
            self._audit(connection, actor, 'SUPPORT_REOPENED', new, {'topic': row['topic'], 'status': 'closed'})
            return request_json(connection, new)

    def inbox(self, actor, status=None, topic=None, include_closed=False, limit=None, cursor=None):
        actor.require('support')                                                                     # SUP-05, SUP-08
        if status is not None and status not in STATUSES:
            raise validation(f"status must be one of {', '.join(STATUSES)}", 'status')
        if topic is not None and topic not in TOPICS:
            raise validation(f"topic must be one of {', '.join(TOPICS)}", 'topic')
        sql, args = 'SELECT * FROM support_requests WHERE 1 = 1', []
        if status:
            sql += ' AND status = ?'
            args.append(status)
        elif not include_closed:
            sql += " AND status != 'closed'"
        if topic:
            sql += ' AND topic = ?'
            args.append(topic)
        # Waiting requests first, oldest waiting at the top; closed ones after, most recently closed first.
        sql += " ORDER BY status = 'closed', CASE WHEN status = 'closed' THEN '' ELSE updated_at END, closed_at DESC, id"
        with self.store.read() as connection:
            rows = connection.execute(sql, args).fetchall()
            result = page([request_json(connection, r, with_messages=False) for r in rows], limit, cursor, 'requests')
            result['hiddenClosed'] = 0 if (include_closed or status) else connection.execute(
                "SELECT COUNT(*) FROM support_requests WHERE status = 'closed'" + (' AND topic = ?' if topic else ''),
                [topic] if topic else []).fetchone()[0]
            result['unfilteredTotal'] = connection.execute('SELECT COUNT(*) FROM support_requests').fetchone()[0]      # VIEW-16
            return result
