"""Append-only audit trail (AUD-01..04). Written in the same transaction as the change it records."""
from contextvars import ContextVar
import csv
import io
import json

from .errors import validation
from .paging import page
from .timeutil import iso_utc, parse_date


REQUEST_ID = ContextVar('request_id', default=None)      # set per request by the API, so an entry leads back to its log line
# AUD-05: what kind of event each action is. Worked out from the action, never stored, so entries of any age have one and
# the two cannot disagree. An action missing here cannot be written: record() raises, and the test of that action fails.
CATEGORIES = {
    'bookings': ('BOOKING_CREATED', 'BOOKING_UPDATED', 'BOOKING_APPROVED', 'BOOKING_REJECTED', 'BOOKING_CHECKED_IN', 'BOOKING_ENDED_EARLY',
                 'BOOKING_CANCELLED', 'BOOKING_RELEASED', 'SERIES_CREATED'),
    'waitlist': ('WAITLIST_JOINED', 'WAITLIST_UPDATED', 'WAITLIST_OFFERED', 'WAITLIST_OFFER_EXPIRED', 'WAITLIST_CLAIMED', 'WAITLIST_LEFT', 'WAITLIST_CLOSED', 'WAITLIST_OFFER_WITHDRAWN'),
    'rooms': ('BUILDING_UPDATED', 'FLOOR_CREATED', 'FLOOR_UPDATED', 'FLOOR_REMOVED', 'FLOOR_RESTORED', 'ROOM_CREATED', 'ROOM_UPDATED',
              'ROOM_DEACTIVATED', 'ROOM_ACTIVATED', 'MAINTENANCE_ADDED', 'MAINTENANCE_REMOVED', 'CLOSURE_CREATED', 'CLOSURE_DELETED'),
    'accounts': ('USER_CREATED', 'USER_UPDATED'),
    'security': ('LOGIN', 'LOGIN_FAILED', 'TEST_SESSION', 'PASSWORD_CHANGED', 'TOKEN_CREATED', 'TOKEN_REVOKED', 'FEED_TOKEN_REGENERATED'),
    'support': ('SUPPORT_CREATED', 'SUPPORT_REPLIED', 'SUPPORT_CLOSED', 'SUPPORT_REOPENED'),
    'configuration': ('CONFIGURATION_CHANGED',),
    'system': ('DATA_ANONYMIZED',),
}
CATEGORY = {action: category for category, actions in CATEGORIES.items() for action in actions}
AUDIT_SQL = 'SELECT a.*, u.display_name AS actor_name FROM audit a LEFT JOIN users u ON u.id = a.actor'


def record(connection, settings, actor, action, entity, entity_id, before=None, after=None):
    if action not in CATEGORY:
        raise LookupError(f'{action} has no category in audit.CATEGORIES (AUD-05)')
    connection.execute('INSERT INTO audit (at, actor, action, entity, entity_id, before, after, via, request_id) VALUES (?,?,?,?,?,?,?,?,?)',
                       (iso_utc(settings.clock.now()), actor.id if hasattr(actor, 'id') else actor, action, entity, entity_id,
                        json.dumps(before, sort_keys=True) if before is not None else None,
                        json.dumps(after, sort_keys=True) if after is not None else None,
                        getattr(actor, 'via', None), REQUEST_ID.get()))


def entry_json(row):
    return {'seq': row['seq'], 'at': row['at'], 'actor': row['actor'], 'actorName': row['actor_name'], 'via': row['via'],
            'requestId': row['request_id'], 'category': CATEGORY[row['action']], 'action': row['action'], 'entity': row['entity'],
            'entityId': row['entity_id'], 'before': json.loads(row['before']) if row['before'] else None,
            'after': json.loads(row['after']) if row['after'] else None}


def query(connection, date_from=None, date_to=None, actor=None, entity=None, entity_id=None, action=None, category=None):
    clauses, params = [], []
    if category:
        wanted = [c.strip() for c in category.split(',')]
        if not set(wanted) <= set(CATEGORIES):
            raise validation(f"category must be one or more of: {', '.join(CATEGORIES)}", 'category')
        actions = [a for c in wanted for a in CATEGORIES[c]]
        clauses.append(f"action IN ({','.join('?' * len(actions))})"); params += actions
    if date_from:
        clauses.append('at >= ?'); params.append(parse_date(date_from, 'from').isoformat())
    if date_to:
        clauses.append("at < date(?, '+1 day')"); params.append(parse_date(date_to, 'to').isoformat())
    for column, value in (('actor', actor), ('entity', entity), ('entity_id', entity_id), ('action', action)):
        if value:
            clauses.append(f'{column} = ?'); params.append(value)
    where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return [entry_json(r) for r in connection.execute(f'{AUDIT_SQL} {where} ORDER BY a.seq', params)]


def listing(connection, limit, cursor, readable, **filters):
    if filters.get('date_from') and filters.get('date_to') and filters['date_from'] > filters['date_to']:
        raise validation('from must not be after to', 'from')
    result = page(query(connection, **filters), limit, cursor, 'entries')
    result['entries'] = [readable(e) for e in result['entries']]
    result['unfilteredTotal'] = connection.execute('SELECT COUNT(*) FROM audit').fetchone()[0]                # VIEW-16
    return result


FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def safe_cell(value):
    """Neutralise spreadsheet formulas in exported text (OWASP CSV injection)."""
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_START) else text


def to_csv(entries):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['seq', 'at', 'actor', 'actorName', 'via', 'requestId', 'category', 'action', 'entity', 'entityId', 'before', 'after'])
    for e in entries:
        writer.writerow([safe_cell(v) for v in (e['seq'], e['at'], e['actor'], e['actorName'], e['via'], e['requestId'], e['category'], e['action'], e['entity'], e['entityId'],
                         json.dumps(e['before'], sort_keys=True) if e['before'] is not None else '',
                         json.dumps(e['after'], sort_keys=True) if e['after'] is not None else '')])
    return out.getvalue()
