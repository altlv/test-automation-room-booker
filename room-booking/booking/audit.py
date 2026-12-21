"""Append-only audit trail (AUD-01..04). Written in the same transaction as the change it records."""
import csv
import io
import json

from .errors import validation
from .paging import page
from .timeutil import iso_utc, parse_date


def record(connection, settings, actor, action, entity, entity_id, before=None, after=None):
    connection.execute('INSERT INTO audit (at, actor, action, entity, entity_id, before, after) VALUES (?,?,?,?,?,?,?)',
                       (iso_utc(settings.clock.now()), actor.id if hasattr(actor, 'id') else actor, action, entity, entity_id,
                        json.dumps(before, sort_keys=True) if before is not None else None,
                        json.dumps(after, sort_keys=True) if after is not None else None))


def entry_json(row):
    return {'seq': row['seq'], 'at': row['at'], 'actor': row['actor'], 'action': row['action'], 'entity': row['entity'],
            'entityId': row['entity_id'], 'before': json.loads(row['before']) if row['before'] else None,
            'after': json.loads(row['after']) if row['after'] else None}


def query(connection, date_from=None, date_to=None, actor=None, entity=None, entity_id=None, action=None):
    clauses, params = [], []
    if date_from:
        clauses.append('at >= ?'); params.append(parse_date(date_from, 'from').isoformat())
    if date_to:
        clauses.append("at < date(?, '+1 day')"); params.append(parse_date(date_to, 'to').isoformat())
    for column, value in (('actor', actor), ('entity', entity), ('entity_id', entity_id), ('action', action)):
        if value:
            clauses.append(f'{column} = ?'); params.append(value)
    where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return [entry_json(r) for r in connection.execute(f'SELECT * FROM audit {where} ORDER BY seq', params)]


def listing(connection, limit, cursor, **filters):
    if filters.get('date_from') and filters.get('date_to') and filters['date_from'] > filters['date_to']:
        raise validation('from must not be after to', 'from')
    return page(query(connection, **filters), limit, cursor, 'entries')


FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def safe_cell(value):
    """Neutralise spreadsheet formulas in exported text (OWASP CSV injection)."""
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_START) else text


def to_csv(entries):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['seq', 'at', 'actor', 'action', 'entity', 'entityId', 'before', 'after'])
    for e in entries:
        writer.writerow([safe_cell(v) for v in (e['seq'], e['at'], e['actor'], e['action'], e['entity'], e['entityId'],
                         json.dumps(e['before'], sort_keys=True) if e['before'] is not None else '',
                         json.dumps(e['after'], sort_keys=True) if e['after'] is not None else '')])
    return out.getvalue()
