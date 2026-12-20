"""Building closures and holidays (CLOS) and room maintenance blocks (ROOM-06)."""
from . import audit
from .bookings import booking_json, system_cancel
from .db import new_id
from .errors import AppError, conflict, not_found, unknown_fields, validation
from .rooms import BLOCKING, building_row, room_row
from .timeutil import iso_utc, local_dt, parse_date, parse_time, to_text

NAME_MAX = 80


def closure_json(row):
    return {'id': row['id'], 'buildingId': row['building_id'], 'name': row['name'], 'date': row['date'],
            'start': to_text(row['start_min']) if row['start_min'] is not None else None,
            'end': to_text(row['end_min']) if row['end_min'] is not None else None, 'wholeDay': row['start_min'] is None,
            'createdBy': row['created_by'], 'createdAt': row['created_at']}


def maintenance_json(row):
    return {'id': row['id'], 'roomId': row['room_id'], 'date': row['date'], 'start': to_text(row['start_min']),
            'end': to_text(row['end_min']), 'reason': row['reason'], 'active': bool(row['active']),
            'createdBy': row['created_by'], 'createdAt': row['created_at']}


def _span(payload, required):
    start, end = payload.get('start'), payload.get('end')
    if start is None and end is None and not required:
        return None, None
    s, e = parse_time(start, 'start'), parse_time(end, 'end')
    if s >= e or s % 15 or e % 15:
        raise validation('start must be before end, both on 15-minute boundaries', 'end')
    return s, e


class ClosureService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    def list(self, building_id=None, date_from=None, date_to=None):
        clauses, params = [], []
        if building_id:
            clauses.append('building_id = ?'); params.append(building_id)
        if date_from:
            clauses.append('date >= ?'); params.append(parse_date(date_from, 'from').isoformat())
        if date_to:
            clauses.append('date <= ?'); params.append(parse_date(date_to, 'to').isoformat())
        where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with self.store.read() as connection:
            return {'closures': [closure_json(r) for r in connection.execute(f'SELECT * FROM closures {where} ORDER BY date, building_id, start_min', params)]}

    def _affected(self, connection, building, day, start, end):
        now = self.settings.clock.local(building['time_zone'])
        rows = connection.execute(f"SELECT b.* FROM bookings b JOIN rooms r ON r.id = b.room_id WHERE r.building_id = ? AND b.date = ? "
                                  f"AND b.status IN {BLOCKING} ORDER BY b.start_min", (building['id'], day)).fetchall()
        return [r for r in rows if (start is None or (r['start_min'] < end and r['end_min'] > start))
                and local_dt(r['date'], r['start_min']) > now]

    def create(self, actor, building_id, payload, confirm=False):
        actor.require_admin()
        unknown = set(payload) - {'name', 'date', 'start', 'end'}
        if unknown:
            raise unknown_fields(unknown)
        name = payload.get('name')
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > NAME_MAX:
            raise validation(f'name is required, at most {NAME_MAX} characters', 'name')
        day = parse_date(payload.get('date')).isoformat()
        start, end = _span(payload, required=False)
        with self.store.write() as connection:
            building = building_row(connection, building_id)
            affected = self._affected(connection, building, day, start, end)
            started = [r for r in affected if r['status'] == 'checked_in']
            if affected and not confirm:                                                          # CLOS-03
                raise conflict('CLOSURE_AFFECTS_BOOKINGS',
                               f'{len(affected)} booking(s) fall in this closure; repeat with confirm=true to cancel them',
                               [{'bookingId': r['id'], 'roomId': r['room_id'], 'start': to_text(r['start_min']), 'end': to_text(r['end_min'])}
                                for r in affected])
            closure_id = new_id(connection, 'CL', self.settings)
            connection.execute('INSERT INTO closures VALUES (?,?,?,?,?,?,?,?)',
                               (closure_id, building_id, name.strip(), day, start, end, actor.id, iso_utc(self.settings.clock.now())))
            cancelled = []
            for row in affected:
                if row not in started:
                    system_cancel(connection, self.settings, actor, row, 'CLOSURE', f'{building["name"]} is closed: {name.strip()}')
                    cancelled.append(row['id'])
            closure = closure_json(connection.execute('SELECT * FROM closures WHERE id = ?', (closure_id,)).fetchone())
            audit.record(connection, self.settings, actor, 'CLOSURE_CREATED', 'closure', closure_id, None, closure | {'cancelledBookings': cancelled})
            return {'closure': closure, 'cancelledBookings': cancelled}

    def delete(self, actor, closure_id):
        actor.require_admin()
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM closures WHERE id = ?', (closure_id,)).fetchone()
            if row is None:
                raise not_found('CLOSURE_NOT_FOUND', 'Closure not found')
            connection.execute('DELETE FROM closures WHERE id = ?', (closure_id,))
            audit.record(connection, self.settings, actor, 'CLOSURE_DELETED', 'closure', closure_id, closure_json(row), None)
            return closure_json(row)

    # ---------- maintenance ----------
    def list_maintenance(self, room_id=None, date=None):
        clauses, params = ['active = 1'], []
        if room_id:
            clauses.append('room_id = ?'); params.append(room_id)
        if date:
            clauses.append('date = ?'); params.append(parse_date(date).isoformat())
        with self.store.read() as connection:
            return {'maintenance': [maintenance_json(r) for r in connection.execute(
                f"SELECT * FROM maintenance WHERE {' AND '.join(clauses)} ORDER BY date, start_min", params)]}

    def add_maintenance(self, actor, room_id, payload, cancel_overlapping=False):
        actor.require_admin()
        unknown = set(payload) - {'date', 'start', 'end', 'reason'}
        if unknown:
            raise unknown_fields(unknown)
        reason = payload.get('reason')
        if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > NAME_MAX:
            raise validation(f'reason is required, at most {NAME_MAX} characters', 'reason')
        day = parse_date(payload.get('date')).isoformat()
        start, end = _span(payload, required=True)
        with self.store.write() as connection:
            room = room_row(connection, room_id)
            now = self.settings.clock.local(room['time_zone'])
            if local_dt(day, end) <= now:
                raise validation('A maintenance block must end in the future', 'end')
            overlapping = connection.execute(f"SELECT * FROM bookings WHERE room_id = ? AND date = ? AND status IN {BLOCKING} "
                                             "AND start_min < ? AND end_min > ? ORDER BY start_min", (room_id, day, end, start)).fetchall()
            block_id = new_id(connection, 'MT', self.settings)
            connection.execute('INSERT INTO maintenance VALUES (?,?,?,?,?,?,?,?,1)',
                               (block_id, room_id, day, start, end, reason.strip(), actor.id, iso_utc(self.settings.clock.now())))
            cancelled = []
            if cancel_overlapping:
                for row in overlapping:
                    if row['status'] != 'checked_in' and local_dt(row['date'], row['start_min']) > now:
                        system_cancel(connection, self.settings, actor, row, 'MAINTENANCE', f"{room['name']} needs maintenance: {reason.strip()}")
                        cancelled.append(row['id'])
            block = maintenance_json(connection.execute('SELECT * FROM maintenance WHERE id = ?', (block_id,)).fetchone())
            audit.record(connection, self.settings, actor, 'MAINTENANCE_ADDED', 'maintenance', block_id, None, block | {'cancelledBookings': cancelled})
            kept = [booking_json(connection, connection.execute('SELECT * FROM bookings WHERE id = ?', (r['id'],)).fetchone(), actor, self.settings)
                    for r in overlapping]
            return {'maintenance': block, 'overlappingBookings': kept, 'cancelledBookings': cancelled}

    def remove_maintenance(self, actor, block_id):
        from .bookings import slot_freed
        actor.require_admin()
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM maintenance WHERE id = ?', (block_id,)).fetchone()
            if row is None:
                raise not_found('MAINTENANCE_NOT_FOUND', 'Maintenance block not found')
            if row['active']:
                connection.execute('UPDATE maintenance SET active = 0 WHERE id = ?', (block_id,))
                audit.record(connection, self.settings, actor, 'MAINTENANCE_REMOVED', 'maintenance', block_id, maintenance_json(row), None)
                slot_freed(connection, self.settings, row['room_id'], row['date'])
            return maintenance_json(connection.execute('SELECT * FROM maintenance WHERE id = ?', (block_id,)).fetchone())
