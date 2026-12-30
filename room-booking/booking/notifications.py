"""In-app notifications written to an internal outbox (NOTIF-01..05). Nothing leaves the system."""
from .db import new_id
from .errors import not_found, validation
from .paging import page
from .timeutil import iso_utc

TYPES = ['BOOKING_CREATED', 'BOOKING_CHANGED', 'BOOKING_CANCELLED', 'BOOKING_APPROVED', 'BOOKING_REJECTED',
         'BOOKING_PENDING', 'BOOKING_RELEASED', 'BOOKING_REMINDER', 'WAITLIST_OFFER', 'WAITLIST_CHANGED', 'SUPPORT_NEW', 'SUPPORT_REPLY', 'PERMISSIONS_CHANGED', 'PASSWORD_RESET', 'DELEGATION_CHANGED']
# Approval decisions and system cancellations cannot be switched off (NOTIF-04).
MANDATORY = {'BOOKING_APPROVED', 'BOOKING_REJECTED', 'BOOKING_RELEASED', 'SUPPORT_REPLY', 'PERMISSIONS_CHANGED', 'PASSWORD_RESET', 'DELEGATION_CHANGED'}   # SUP-06


def enabled(connection, user_id, kind, mandatory=False):
    if mandatory or kind in MANDATORY:
        return True
    row = connection.execute('SELECT enabled FROM notification_prefs WHERE user_id = ? AND type = ?', (user_id, kind)).fetchone()
    return row is None or bool(row['enabled'])


def notify(connection, settings, recipients, kind, booking_id, subject, body, mandatory=False, support_request_id=None):
    sent = []
    for user_id in dict.fromkeys(recipients):   # unique, in order
        active = connection.execute('SELECT active FROM users WHERE id = ?', (user_id,)).fetchone()
        if not active or not active['active'] or not enabled(connection, user_id, kind, mandatory):
            continue
        notification_id = new_id(connection, 'NT', settings)
        connection.execute('INSERT INTO notifications (id, recipient_id, type, booking_id, subject, body, created_at, '
                           'support_request_id) VALUES (?,?,?,?,?,?,?,?)',
                           (notification_id, user_id, kind, booking_id, subject, body, iso_utc(settings.clock.now()),
                            support_request_id))
        sent.append(notification_id)
    return sent


def notification_json(row):
    return {'id': row['id'], 'recipientId': row['recipient_id'], 'type': row['type'], 'bookingId': row['booking_id'],
            'subject': row['subject'], 'body': row['body'], 'createdAt': row['created_at'], 'readAt': row['read_at'],
            'supportRequestId': row['support_request_id']}


def inbox(connection, user_id, unread_only, limit, cursor):
    sql = 'SELECT * FROM notifications WHERE recipient_id = ?' + (' AND read_at IS NULL' if unread_only else '') + ' ORDER BY created_at DESC, id DESC'
    items = [notification_json(r) for r in connection.execute(sql, (user_id,))]
    result = page(items, limit, cursor, 'notifications')
    result['unread'] = connection.execute('SELECT COUNT(*) FROM notifications WHERE recipient_id = ? AND read_at IS NULL', (user_id,)).fetchone()[0]
    return result


def mark_read(connection, settings, user_id, notification_id=None):
    now = iso_utc(settings.clock.now())
    if notification_id is None:
        connection.execute('UPDATE notifications SET read_at = ? WHERE recipient_id = ? AND read_at IS NULL', (now, user_id))
        return None
    row = connection.execute('SELECT * FROM notifications WHERE id = ? AND recipient_id = ?', (notification_id, user_id)).fetchone()
    if row is None:
        raise not_found('NOTIFICATION_NOT_FOUND', 'Notification not found')
    if row['read_at'] is None:
        connection.execute('UPDATE notifications SET read_at = ? WHERE id = ?', (now, notification_id))
    return notification_json(connection.execute('SELECT * FROM notifications WHERE id = ?', (notification_id,)).fetchone())


def preferences(connection, user_id):
    stored = {r['type']: bool(r['enabled']) for r in connection.execute('SELECT * FROM notification_prefs WHERE user_id = ?', (user_id,))}
    return [{'type': t, 'enabled': True if t in MANDATORY else stored.get(t, True), 'mandatory': t in MANDATORY} for t in TYPES]


def set_preferences(connection, user_id, changes):
    if not isinstance(changes, dict) or not changes:
        raise validation('Send an object of {"TYPE": true|false}')
    for kind, value in changes.items():
        if kind not in TYPES:
            raise validation(f"Unknown notification type. Types: {', '.join(TYPES)}", 'preferences')
        if not isinstance(value, bool):
            raise validation(f'{kind} must be true or false', kind)
        if kind in MANDATORY and not value:
            raise validation(f'{kind} notifications cannot be turned off', kind)
        connection.execute('INSERT INTO notification_prefs VALUES (?,?,?) ON CONFLICT(user_id, type) DO UPDATE SET enabled = excluded.enabled',
                           (user_id, kind, int(value)))
    return preferences(connection, user_id)


def outbox(connection, recipient=None, kind=None):
    clauses, params = [], []
    if recipient:
        clauses.append('(recipient_id = ? OR recipient_id = (SELECT id FROM users WHERE username = ?))'); params += [recipient, recipient]
    if kind:
        clauses.append('type = ?'); params.append(kind)
    where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return [notification_json(r) for r in connection.execute(f'SELECT * FROM notifications {where} ORDER BY created_at, id', params)]
