"""Buildings, rooms, schedules, search and suggestions (ROOM, SRCH, CAL-01/03)."""
from datetime import date as date_type, datetime, timedelta
import json

from .errors import AppError, conflict, not_found, rule, unknown_fields, validation
from .matching import find
from .timeutil import local_dt, parse_date, parse_moment, parse_time, to_text

EQUIPMENT = ['projector', 'screen', 'whiteboard', 'video', 'phone']
ACCESSIBILITY = ['step-free', 'hearing-loop', 'adjustable-table']
BLOCKING = ('pending', 'active', 'checked_in')
ROLES = ['employee', 'assistant', 'admin', 'auditor']
DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
ROOM_SQL = ('SELECT r.*, b.time_zone, b.opening_hours, b.name AS building_name, f.name AS floor_name FROM rooms r '
            'JOIN buildings b ON b.id = r.building_id JOIN floors f ON f.building_id = r.building_id AND f.id = r.floor')
NOTES_MAX = 500


# ---------- rows and JSON ----------
def building_row(connection, building_id):
    if not isinstance(building_id, str):
        raise validation('buildingId must be text', 'buildingId')
    row = connection.execute('SELECT * FROM buildings WHERE id = ?', (building_id,)).fetchone()
    if row is None:
        raise not_found('BUILDING_NOT_FOUND', 'Building not found')
    return row


def opening(row, day):
    """(open_min, close_min) for a building (or room row joined with it) on a date, or None when closed that weekday."""
    hours = json.loads(row['opening_hours']).get(str(day.weekday()))
    return (parse_time(hours[0], 'open'), parse_time(hours[1], 'close')) if hours else None


def building_json(row):
    hours = json.loads(row['opening_hours'])
    return {'id': row['id'], 'name': row['name'], 'address': row['address'], 'timeZone': row['time_zone'],
            'openingHours': {day: hours.get(str(i)) for i, day in enumerate(DAYS)}}


def room_row(connection, room_id, include_inactive=True):
    if not isinstance(room_id, str):
        raise validation('roomId must be text', 'roomId')
    row = connection.execute(ROOM_SQL + ' WHERE r.id = ?', (room_id,)).fetchone()
    if row is None or (not include_inactive and not row['active']):
        raise not_found('ROOM_NOT_FOUND', 'Room not found')
    return row


def longest(row, settings):
    """The longest booking a room takes: its own limit, but never more than the general one (ROOM-07, CONF-01)."""
    return min(row['max_duration_min'] or settings.max_duration_minutes, settings.max_duration_minutes)


def room_policies(row, settings):
    return {'maxDurationMinutes': longest(row, settings),
            'requiresApproval': bool(row['requires_approval']),
            'bufferMinutes': row['buffer_min'], 'checkInRequired': bool(row['check_in_required'])}


def room_json(row, settings):
    return {'id': row['id'], 'buildingId': row['building_id'], 'buildingName': row['building_name'], 'timeZone': row['time_zone'],
            'name': row['name'], 'floor': row['floor'], 'floorName': row['floor_name'], 'capacity': row['capacity'],
            'sizeM2': row['size_m2'], 'notes': row['notes'],
            'equipment': json.loads(row['equipment']), 'accessibility': json.loads(row['accessibility']),
            'policies': room_policies(row, settings), 'active': bool(row['active']),
            'activeFrom': row['active_from'], 'activeTo': row['active_to'], 'bookable': bool(row['bookable']), 'offLimitsFrom': row['off_from']}


# ---------- availability primitives ----------
def within_dates(room, day):
    """ROOM-10: whether a date is inside the room's dates; both ends count, and an empty end is open."""
    return (room['active_from'] or '') <= day.isoformat() <= (room['active_to'] or '9999')


def off_limits(room, day, end):
    """ROOM-11: whether a slot that ends at `end` runs past the moment the room goes off limits."""
    return not room['bookable'] and f'{day}T{to_text(end)}' > room['off_from']


def room_closed(room, day, end):
    """Why the room cannot be booked until `end` on a date; None when it can (ROOM-05, ROOM-10, ROOM-11)."""
    if not room['active']:
        return 'inactive'
    if not within_dates(room, day):
        return 'outside-dates'
    return 'not-bookable' if off_limits(room, day, end) else None


def dates_text(room):
    """The room's dates as people read them, e.g. "from 01/02/2027 to 30/06/2027"."""
    return ' '.join(f"{word} {date_type.fromisoformat(room[key]):%d/%m/%Y}" for word, key in (('from', 'active_from'), ('to', 'active_to')) if room[key])


def off_text(room):
    """The moment a room goes off limits as people read it, e.g. "05/01/2027 12:00" (office time of its building)."""
    return f"{datetime.fromisoformat(room['off_from']):%d/%m/%Y %H:%M}"


def closure_on(connection, building_id, day, start=None, end=None):
    for row in connection.execute('SELECT * FROM closures WHERE building_id = ? AND date = ? ORDER BY start_min', (building_id, day)):
        if row['start_min'] is None or start is None or (row['start_min'] < end and row['end_min'] > start):
            return row
    return None


def maintenance_on(connection, room, day, start, end):
    return connection.execute('SELECT id, start_min, end_min FROM maintenance WHERE room_id = ? AND date = ? AND active = 1 '
                              'AND start_min < ? AND end_min > ? ORDER BY start_min LIMIT 1', (room['id'], day, end, start)).fetchone()


def clash(connection, room, day, start, end, ignore_id=None):
    """First booking (respecting the room's cleaning buffer, BR-20) or maintenance block overlapping the slot."""
    buffer = room['buffer_min'] or 0
    row = connection.execute(
        f"SELECT id, start_min, end_min FROM bookings WHERE room_id = ? AND date = ? AND status IN {BLOCKING} "
        "AND start_min < ? AND end_min + ? > ? AND id IS NOT ? ORDER BY start_min LIMIT 1",
        (room['id'], day, end + buffer, buffer, start, ignore_id)).fetchone()
    if row is not None:
        return {'conflictType': 'booking', 'conflictingBookingId': row['id'], 'start': to_text(row['start_min']), 'end': to_text(row['end_min'])}
    row = maintenance_on(connection, room, day, start, end)
    if row is not None:
        return {'conflictType': 'maintenance', 'maintenanceId': row['id'], 'start': to_text(row['start_min']), 'end': to_text(row['end_min'])}
    return None


# Every reason slot_problem can give. tests/test_preconditions.py tries each one against every way of getting a booking,
# and fails when a reason is added here without a row there.
REASONS = ('inactive', 'outside-dates', 'not-bookable', 'closed-day', 'outside-opening-hours', 'closure', 'past', 'too-long', 'maintenance', 'booked')


def slot_problem(connection, room, day, start, end, now_local, most):
    """Why a room cannot be used for a slot (None when it can), without format or attendee checks. `most`: see longest()."""
    closed = room_closed(room, day, end)
    if closed:
        return closed
    hours = opening(room, day)
    if hours is None:
        return 'closed-day'
    if start < hours[0] or end > hours[1]:
        return 'outside-opening-hours'
    if closure_on(connection, room['building_id'], day.isoformat(), start, end):
        return 'closure'
    if local_dt(day, start) <= now_local:
        return 'past'
    if end - start > most:
        return 'too-long'
    found = clash(connection, room, day.isoformat(), start, end)
    return None if found is None else 'maintenance' if found['conflictType'] == 'maintenance' else 'booked'


def free_rooms(connection, settings, booking, old=None):
    """ROOM-11: the other rooms of the building that can take a booking as it is, best first: the fewest features of its room
    missing, then the smallest. `old`: its room as it was, when that has just been changed."""
    old = old or room_row(connection, booking['room_id'])
    needed = set(json.loads(old['equipment']) + json.loads(old['accessibility']))
    day, now_local = date_type.fromisoformat(booking['date']), settings.clock.local(old['time_zone'])
    free = [r for r in connection.execute(ROOM_SQL + ' WHERE r.building_id = ? AND r.id <> ? AND r.capacity >= ?',
                                          (old['building_id'], old['id'], booking['attendee_count'])).fetchall()
            if slot_problem(connection, r, day, booking['start_min'], booking['end_min'], now_local, longest(r, settings)) is None]
    return sorted(free, key=lambda r: (len(needed - set(json.loads(r['equipment']) + json.loads(r['accessibility']))), r['capacity'], r['name']))


def _minutes(text):
    return int(text[:2]) * 60 + int(text[3:])


class RoomService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    # ---------- buildings ----------
    def list_buildings(self):
        with self.store.read() as connection:
            return [building_json(r) for r in connection.execute('SELECT * FROM buildings ORDER BY name')]

    def get_building(self, building_id):
        with self.store.read() as connection:
            return building_json(building_row(connection, building_id))

    def update_building(self, actor, building_id, changes, cancel_outside=False):
        from .audit import record
        actor.require('settings')
        allowed = {'name', 'address', 'openingHours'}
        if not changes or set(changes) - allowed:
            raise validation(f"Give one or more of: {', '.join(sorted(allowed))}")
        with self.store.write() as connection:
            row = building_row(connection, building_id)
            before = building_json(row)
            name = changes.get('name', row['name'])
            address = changes.get('address', row['address'])
            if not isinstance(name, str) or not name.strip() or not isinstance(address, str) or not address.strip():
                raise validation('name and address must not be blank')
            hours = self._parse_hours(changes['openingHours']) if 'openingHours' in changes else json.loads(row['opening_hours'])
            outside = []                                                                          # CONF-02: listed first, never silently
            for room in connection.execute(ROOM_SQL + ' WHERE r.building_id = ? ORDER BY r.name', (building_id,)).fetchall() if 'openingHours' in changes else ():
                for b in self._upcoming(connection, room):
                    span = opening({'opening_hours': json.dumps(hours)}, date_type.fromisoformat(b['date']))
                    if span is None or b['start_min'] < span[0] or b['end_min'] > span[1]:
                        outside.append(b)
            if outside and not cancel_outside:
                raise conflict('BOOKINGS_OUTSIDE_HOURS',
                               f"{len(outside)} future booking(s) fall outside these hours; repeat with cancelOutside=true to cancel them",
                               [{'bookingId': b['id'], 'date': b['date'], 'start': to_text(b['start_min']), 'end': to_text(b['end_min'])} for b in outside])
            connection.execute('UPDATE buildings SET name = ?, address = ?, opening_hours = ? WHERE id = ?',
                               (name.strip(), address.strip(), json.dumps(hours), building_id))
            after = building_json(building_row(connection, building_id))
            cancelled = self._cancel_all(connection, actor, outside, 'HOURS_CHANGED', f"{after['name']} has new opening hours")
            record(connection, self.settings, actor, 'BUILDING_UPDATED', 'building', building_id, before, after | ({'cancelledBookings': cancelled} if cancelled else {}))
            return after

    @staticmethod
    def _parse_hours(value):
        if not isinstance(value, dict) or set(value) - set(DAYS):
            raise validation(f"openingHours keys must be among {', '.join(DAYS)}", 'openingHours')
        hours = {}
        for index, day in enumerate(DAYS):
            span = value.get(day)
            if span is None:
                continue
            if not isinstance(span, list) or len(span) != 2:
                raise validation(f'openingHours.{day} must be ["HH:MM", "HH:MM"] or null', 'openingHours')
            start, end = parse_time(span[0], f'openingHours.{day}'), parse_time(span[1], f'openingHours.{day}')
            if start % 15 or end % 15 or start >= end:
                raise validation(f'openingHours.{day} must open before it closes, on 15-minute boundaries', 'openingHours')
            hours[str(index)] = [to_text(start), to_text(end)]
        return hours

    # ---------- rooms ----------
    def get_room(self, actor, room_id):
        with self.store.read() as connection:
            return room_json(room_row(connection, room_id, include_inactive=actor.can_read_all or actor.may('rooms')), self.settings)

    @staticmethod
    def _split(value, known, field):
        items = {item.strip() for item in (value or '').split(',') if item.strip()}
        unknown = items - set(known)
        if unknown:
            raise validation(f"Unknown {field}. Known: {', '.join(known)}", field)
        return items

    def _filtered_rooms(self, connection, actor, building_id=None, floor=None, min_capacity=None, equipment=None,
                        accessibility=None, include_inactive=False, room_ids=None):
        if include_inactive and not actor.is_auditor and not actor.may('rooms'):
            raise AppError(403, 'FORBIDDEN', 'Only facility admins and auditors can list inactive rooms')
        wanted_eq = self._split(equipment, EQUIPMENT, 'equipment')
        wanted_acc = self._split(accessibility, ACCESSIBILITY, 'accessibility')
        if building_id:
            building_row(connection, building_id)
        result = []
        for row in connection.execute(ROOM_SQL).fetchall():
            if (not include_inactive and not row['active']) or (building_id and row['building_id'] != building_id):
                continue
            if (floor is not None and row['floor'] != floor) or (room_ids and row['id'] not in room_ids):
                continue
            if min_capacity is not None and row['capacity'] < min_capacity:
                continue
            if not wanted_eq <= set(json.loads(row['equipment'])) or not wanted_acc <= set(json.loads(row['accessibility'])):
                continue
            result.append(row)
        # Best fit first (SRCH-05): smallest room that fits, then floor, then name.
        result.sort(key=lambda r: (r['capacity'], r['floor'], r['name']))
        return result, wanted_eq

    def list_rooms(self, actor, building_id=None, floor=None, min_capacity=None, equipment=None, accessibility=None,
                   date=None, start=None, end=None, only_available=False, include_inactive=False, q=None):
        window = None
        if any(v is not None for v in (date, start, end)):
            if None in (date, start, end):
                raise validation('date, start and end must be given together to check availability')
            window = (parse_date(date), parse_time(start, 'start'), parse_time(end, 'end'))
            if window[1] >= window[2]:
                raise validation('start must be before end', 'end')
        with self.store.read() as connection:
            rows, wanted_eq = self._filtered_rooms(connection, actor, building_id, floor, min_capacity, equipment,
                                                   accessibility, include_inactive)
            similar, named = False, None
            if q is not None:                                                                     # SRCH-08
                rows, similar = find([(r, f"{r['name']} {r['id']} {r['building_name']} {r['floor_name']}") for r in rows], q)
                named = {r['id'] for r in rows}
            rooms = []
            for row in rows:
                room = room_json(row, self.settings)
                if window:
                    problem = slot_problem(connection, row, *window, self.settings.clock.local(row['time_zone']), longest(row, self.settings))
                    room['available'] = problem is None
                    room['unavailableReason'] = problem
                    if only_available and problem:
                        continue
                rooms.append(room)
            result = {'rooms': rooms, 'similar': similar}
            if window:
                result['suggestions'] = [] if any(r['available'] for r in rooms) or named == set() else self._suggest(
                    connection, actor, window, building_id, floor, min_capacity, wanted_eq, accessibility, named)
            return result

    def _suggest(self, connection, actor, window, building_id, floor, min_capacity, wanted_eq, accessibility, named=None):
        """SRCH-04: nearest free slot of the same length in matching rooms, then rooms missing one feature."""
        day, start, end = window
        length = end - start
        found = []
        rows, _ = self._filtered_rooms(connection, actor, building_id, floor, min_capacity, ','.join(wanted_eq), accessibility, room_ids=named)
        for row in rows:
            hours = opening(row, day)
            if hours is None or length > longest(row, self.settings):
                continue
            now_local = self.settings.clock.local(row['time_zone'])
            for step in range(15, 24 * 60, 15):
                hit = next((c for c in (start + step, start - step)   # later first on a tie
                            if slot_problem(connection, row, day, c, c + length, now_local, length) is None), None)
                if hit is not None:
                    found.append((step, {'type': 'other-time', 'roomId': row['id'], 'roomName': row['name'],
                                         'date': day.isoformat(), 'start': to_text(hit), 'end': to_text(hit + length)}))
                    break
                if start + step > hours[1] and start - step < hours[0]:
                    break
        found.sort(key=lambda item: item[0])     # stable: best fit stays first among equal distances
        result = [item[1] for item in found[:3]]
        if len(result) < 3 and wanted_eq:
            others, _ = self._filtered_rooms(connection, actor, building_id, floor, min_capacity, None, accessibility, room_ids=named)
            for row in others:
                missing = wanted_eq - set(json.loads(row['equipment']))
                if len(missing) == 1 and slot_problem(connection, row, day, start, end, self.settings.clock.local(row['time_zone']), longest(row, self.settings)) is None:
                    result.append({'type': 'missing-feature', 'roomId': row['id'], 'roomName': row['name'], 'date': day.isoformat(),
                                   'start': to_text(start), 'end': to_text(end), 'missing': sorted(missing)[0]})
                    if len(result) == 3:
                        break
        return result

    def find_time(self, actor, date_from, date_to, duration, min_capacity=None, room_ids=None, building_id=None, equipment=None):
        """SRCH-07: the first 10 free slots of a given length."""
        first, last = parse_date(date_from, 'from'), parse_date(date_to, 'to')
        if last < first:
            raise validation('to must not be before from', 'to')
        if (last - first).days > 31:
            raise validation('The date range may span at most 31 days', 'to')
        if type(duration) is not int or duration < 15 or duration % 15 or duration > self.settings.max_duration_minutes:
            raise validation(f'duration must be 15 to {self.settings.max_duration_minutes} minutes in 15-minute steps', 'duration')
        ids = {i.strip() for i in room_ids.split(',') if i.strip()} if room_ids else None
        slots = []
        with self.store.read() as connection:
            rows, _ = self._filtered_rooms(connection, actor, building_id, None, min_capacity, equipment, None, room_ids=ids)
            day = first
            while day <= last and len(slots) < 10:
                found = []
                for row in rows:
                    hours = opening(row, day)
                    if hours is None or duration > longest(row, self.settings):
                        continue
                    now_local = self.settings.clock.local(row['time_zone'])
                    for start in range(hours[0], hours[1] - duration + 1, 15):
                        if slot_problem(connection, row, day, start, start + duration, now_local, duration) is None:
                            found.append((start, row['capacity'], row['id'], row['name']))
                for start, _, room_id, name in sorted(found)[:10 - len(slots)]:
                    slots.append({'roomId': room_id, 'roomName': name, 'date': day.isoformat(),
                                  'start': to_text(start), 'end': to_text(start + duration)})
                day += timedelta(days=1)
        return {'slots': slots}

    def schedule(self, actor, room_id, date, connection=None):
        from .bookings import booking_json
        if connection is None:
            with self.store.read() as connection:
                return self.schedule(actor, room_id, date, connection)
        day = parse_date(date)
        row = room_row(connection, room_id, include_inactive=actor.can_read_all or actor.may('rooms'))
        hours = opening(row, day)
        bookings = [booking_json(connection, b, actor, self.settings) for b in connection.execute(
            f"SELECT * FROM bookings WHERE room_id = ? AND date = ? AND status IN {BLOCKING} ORDER BY start_min", (room_id, day.isoformat()))]
        blocks = [{'id': m['id'], 'start': to_text(m['start_min']), 'end': to_text(m['end_min']), 'reason': m['reason']}
                  for m in connection.execute('SELECT * FROM maintenance WHERE room_id = ? AND date = ? AND active = 1 ORDER BY start_min',
                                              (room_id, day.isoformat()))]
        closures = [{'id': c['id'], 'name': c['name'],
                     'start': to_text(c['start_min']) if c['start_min'] is not None else None,
                     'end': to_text(c['end_min']) if c['end_min'] is not None else None}
                    for c in connection.execute('SELECT * FROM closures WHERE building_id = ? AND date = ?', (row['building_id'], day.isoformat()))]
        free = []
        closed = room_closed(row, day, hours[0] + 1 if hours else 1)          # the whole day; off limits later on: see busy
        if hours and not closed and not any(c['start'] is None for c in closures):
            busy = sorted([(_minutes(b['start']), _minutes(b['end']) + (row['buffer_min'] or 0)) for b in bookings] +
                          [(_minutes(m['start']), _minutes(m['end'])) for m in blocks] +
                          [(_minutes(c['start']), _minutes(c['end'])) for c in closures] +
                          ([(_minutes(row['off_from'][11:]), hours[1])] if off_limits(row, day, hours[1]) else []))      # ROOM-11
            cursor = hours[0]
            for s, e in busy:
                if s > cursor:
                    free.append({'start': to_text(cursor), 'end': to_text(min(s, hours[1]))})
                cursor = max(cursor, e)
            if cursor < hours[1]:
                free.append({'start': to_text(cursor), 'end': to_text(hours[1])})
        return {'room': room_json(row, self.settings), 'date': day.isoformat(),
                'openingHours': {'open': to_text(hours[0]), 'close': to_text(hours[1])} if hours else None,
                'unavailableReason': closed, 'bookings': bookings, 'maintenance': blocks, 'closures': closures, 'free': free}

    def building_schedule(self, actor, building_id, date):
        """All rooms of a building for one day in a single response (NFR-04)."""
        parse_date(date)
        with self.store.read() as connection:
            building = building_row(connection, building_id)
            rows, _ = self._filtered_rooms(connection, actor, building_id)
            rows.sort(key=lambda r: (r['floor'], r['name']))
            return {'building': building_json(building), 'date': date,
                    'rooms': [self.schedule(actor, r['id'], date, connection) for r in rows]}

    def week(self, actor, room_id, date):
        day = parse_date(date)
        monday = day - timedelta(days=day.weekday())
        with self.store.read() as connection:
            return {'roomId': room_id, 'weekStart': monday.isoformat(),
                    'days': [self.schedule(actor, room_id, (monday + timedelta(days=i)).isoformat(), connection) for i in range(7)]}

    # ---------- admin ----------
    def _room_values(self, payload, time_zone, current=None):
        current = current or {}

        def pick(key, default=None):
            return payload[key] if key in payload else current.get(key, default)
        name = pick('name')
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
            raise validation('name is required, at most 40 characters', 'name')
        floor = pick('floor')
        if type(floor) is not int or not -5 <= floor <= 100:
            raise validation('floor must be a whole number from -5 to 100', 'floor')
        capacity = pick('capacity')
        if type(capacity) is not int or not 1 <= capacity <= 500:
            raise validation('capacity must be a whole number from 1 to 500', 'capacity')
        size = pick('sizeM2')
        if size is not None and (type(size) is not int or not 1 <= size <= 5000):
            raise validation('sizeM2 must be a whole number from 1 to 5000, or null', 'sizeM2')
        notes = pick('notes', '')
        if not isinstance(notes, str) or len(notes.strip()) > NOTES_MAX:
            raise validation(f'notes must be text of at most {NOTES_MAX} characters', 'notes')
        span = {}
        for field in ('activeFrom', 'activeTo'):                                                  # ROOM-10
            value = pick(field)
            span[field] = None if value is None else parse_date(value, field).isoformat()
        if span['activeFrom'] and span['activeTo'] and span['activeFrom'] > span['activeTo']:
            raise validation('activeTo must not be before activeFrom', 'activeTo')
        bookable = pick('bookable', True)                                                         # ROOM-11
        if not isinstance(bookable, bool):
            raise validation('bookable must be true or false', 'bookable')
        off_from = pick('offLimitsFrom')
        if bookable:
            if payload.get('offLimitsFrom') is not None:
                raise validation('offLimitsFrom needs bookable=false', 'offLimitsFrom')
            off_from = None
        elif off_from is None:
            off_from = f'{self.settings.clock.local(time_zone):%Y-%m-%dT%H:%M}'                    # no moment given: now
        else:
            off_from = parse_moment(off_from, 'offLimitsFrom')
        equipment, accessibility = pick('equipment', []), pick('accessibility', [])
        for field, value, known in (('equipment', equipment, EQUIPMENT), ('accessibility', accessibility, ACCESSIBILITY)):
            if not isinstance(value, list) or any(v not in known for v in value):
                raise validation(f"{field} must be a list drawn from: {', '.join(known)}", field)
        policies = dict(current.get('policies') or {})
        if 'policies' in payload:
            if not isinstance(payload['policies'], dict):
                raise validation('policies must be an object', 'policies')
            policies.update(payload['policies'])
        unknown = set(policies) - {'maxDurationMinutes', 'requiresApproval', 'bufferMinutes', 'checkInRequired'}
        if unknown:
            raise validation('Unknown policy. Known: bufferMinutes, checkInRequired, maxDurationMinutes, requiresApproval', 'policies')
        max_duration = policies.get('maxDurationMinutes')
        if max_duration is not None and (type(max_duration) is not int or max_duration < 15 or max_duration % 15 or max_duration > self.settings.max_duration_minutes):
            raise validation(f'policies.maxDurationMinutes must be 15 to {self.settings.max_duration_minutes} in 15-minute steps', 'policies')
        buffer = policies.get('bufferMinutes', 0)
        if type(buffer) is not int or buffer < 0 or buffer > 60 or buffer % 5:
            raise validation('policies.bufferMinutes must be 0 to 60 in 5-minute steps', 'policies')
        for flag in ('requiresApproval', 'checkInRequired'):
            if flag in policies and not isinstance(policies[flag], bool):
                raise validation(f'policies.{flag} must be true or false', 'policies')
        return {'name': name.strip(), 'floor': floor, 'capacity': capacity, 'size_m2': size, 'notes': notes.strip(), 'equipment': list(dict.fromkeys(equipment)),
                'accessibility': list(dict.fromkeys(accessibility)),
                'max_duration_min': None if max_duration in (None, self.settings.max_duration_minutes) else max_duration,
                'requires_approval': int(policies.get('requiresApproval', False)),
                'buffer_min': buffer, 'check_in_required': int(policies.get('checkInRequired', True)),
                'active_from': span['activeFrom'], 'active_to': span['activeTo'], 'bookable': int(bookable), 'off_from': off_from}

    @staticmethod
    def _require_floor(connection, building_id, floor):
        """ROOM-09: a room is on one of its building's floors, and not on a removed one."""
        if connection.execute('SELECT 1 FROM floors WHERE building_id = ? AND id = ? AND active = 1', (building_id, floor)).fetchone() is None:
            raise rule('UNKNOWN_FLOOR', f'This building has no floor {floor}; add the floor first', [{'field': 'floor'}])

    def create_room(self, actor, payload):
        from .audit import record
        from .db import new_id
        actor.require('rooms')
        unknown = set(payload) - {'id', 'buildingId', 'name', 'floor', 'capacity', 'sizeM2', 'notes', 'equipment', 'accessibility', 'policies',
                                  'activeFrom', 'activeTo', 'bookable', 'offLimitsFrom'}
        if unknown:
            raise unknown_fields(unknown)
        with self.store.write() as connection:
            values = self._room_values(payload, building_row(connection, payload.get('buildingId') or '')['time_zone'])
            self._require_floor(connection, payload['buildingId'], values['floor'])
            room_id = payload.get('id') or new_id(connection, 'R', self.settings)
            if not isinstance(room_id, str) or not room_id.startswith('R-') or len(room_id) > 24:
                raise validation('id must start with "R-" and be at most 24 characters', 'id')
            if connection.execute('SELECT 1 FROM rooms WHERE id = ?', (room_id,)).fetchone():
                raise conflict('ROOM_EXISTS', 'A room with this ID already exists')
            connection.execute('INSERT INTO rooms VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)',
                               (room_id, payload['buildingId'], values['name'], values['floor'], values['capacity'],
                                json.dumps(values['equipment']), json.dumps(values['accessibility']), values['max_duration_min'],
                                values['requires_approval'], values['buffer_min'], values['check_in_required'],
                                values['size_m2'], values['notes'], values['active_from'], values['active_to'], values['bookable'], values['off_from']))
            room = room_json(room_row(connection, room_id), self.settings)
            record(connection, self.settings, actor, 'ROOM_CREATED', 'room', room_id, None, room)
            return room

    def update_room(self, actor, room_id, payload, confirm=False, cancel_outside=False):
        from .audit import record
        from .bookings import empty_room
        from .waitlist import settle_waitlist
        actor.require('rooms')
        unknown = set(payload) - {'name', 'floor', 'capacity', 'sizeM2', 'notes', 'equipment', 'accessibility', 'policies', 'activeFrom', 'activeTo', 'bookable', 'offLimitsFrom'}
        if unknown:
            raise unknown_fields(unknown)
        if not payload:
            raise validation('Give at least one field to change')
        with self.store.write() as connection:
            row = room_row(connection, room_id)
            before = room_json(row, self.settings)
            current = dict(before)
            current['policies'] = dict(before['policies'])
            current['policies'].pop('maxDurationMinutes')
            values = self._room_values(payload, row['time_zone'], current)
            if 'maxDurationMinutes' not in (payload.get('policies') or {}):
                values['max_duration_min'] = row['max_duration_min']          # its own limit, also while the general one is shorter
            if values['floor'] != row['floor']:
                self._require_floor(connection, row['building_id'], values['floor'])
            if values['capacity'] < row['capacity']:
                now_local = self.settings.clock.local(row['time_zone'])
                too_big = [r['id'] for r in connection.execute(
                    f"SELECT id, date, start_min FROM bookings WHERE room_id = ? AND status IN {BLOCKING} AND attendee_count > ? "
                    "ORDER BY date, start_min", (room_id, values['capacity'])) if local_dt(r['date'], r['start_min']) > now_local]
                if too_big and not confirm:
                    raise conflict('CAPACITY_BELOW_BOOKINGS',
                                   f"{len(too_big)} future booking(s) have more attendees than {values['capacity']}; repeat with confirm=true to proceed",
                                   [{'bookingId': b} for b in too_big])
            outside = [b for b in self._upcoming(connection, row)
                       if not within_dates(values, date_type.fromisoformat(b['date']))]
            if outside and not cancel_outside:                                                   # ROOM-10: listed first, never silently
                raise conflict('BOOKINGS_OUTSIDE_DATES',
                               f"{len(outside)} future booking(s) fall outside these dates; repeat with cancelOutside=true to move or cancel them",
                               [{'bookingId': b['id'], 'date': b['date'], 'start': to_text(b['start_min']), 'end': to_text(b['end_min'])} for b in outside])
            connection.execute('UPDATE rooms SET name=?, floor=?, capacity=?, equipment=?, accessibility=?, max_duration_min=?, '
                               'requires_approval=?, buffer_min=?, check_in_required=?, size_m2=?, notes=?, '
                               'active_from=?, active_to=?, bookable=?, off_from=? WHERE id=?',
                               (values['name'], values['floor'], values['capacity'], json.dumps(values['equipment']),
                                json.dumps(values['accessibility']), values['max_duration_min'], values['requires_approval'],
                                values['buffer_min'], values['check_in_required'],
                                values['size_m2'], values['notes'], values['active_from'], values['active_to'], values['bookable'], values['off_from'], room_id))
            updated = room_row(connection, room_id)
            after = room_json(updated, self.settings)
            gone = {b['id']: ('ROOM_DATES_CHANGED', f"{row['name']} can only be booked {dates_text(updated)}") for b in outside}
            leaving = [b for b in self._upcoming(connection, updated) if b['id'] in gone or off_limits(updated, b['date'], b['end_min'])]
            changed = empty_room(connection, self.settings, actor, row, leaving,
                                 lambda b: gone.get(b['id']) or ('ROOM_DEACTIVATED', f"{row['name']} is not available for booking from {off_text(updated)}"))
            record(connection, self.settings, actor, 'ROOM_UPDATED', 'room', room_id, before, after | (changed if leaving else {}))
            if any(before[k] != after[k] for k in ('activeFrom', 'activeTo', 'bookable', 'offLimitsFrom')):
                settle_waitlist(connection, self.settings, actor, updated)
            return after | changed

    def _upcoming(self, connection, room):
        """Bookings of a room that have not started and still stand; a meeting under way is never touched."""
        now_local = self.settings.clock.local(room['time_zone'])
        return [b for b in connection.execute("SELECT * FROM bookings WHERE room_id = ? AND status IN ('pending','active') "
                                              "ORDER BY date, start_min", (room['id'],)).fetchall()
                if local_dt(b['date'], b['start_min']) > now_local]

    def _cancel_all(self, connection, actor, bookings, reason, note):
        from .bookings import system_cancel
        for b in bookings:
            system_cancel(connection, self.settings, actor, b, reason, note)
        return [b['id'] for b in bookings]

    def set_active(self, actor, room_id, active):
        from .audit import record
        from .bookings import empty_room
        from .waitlist import settle_waitlist
        actor.require('rooms')
        with self.store.write() as connection:
            row = room_row(connection, room_id)
            if bool(row['active']) == active:
                return {'room': room_json(row, self.settings), 'movedBookings': [], 'cancelledBookings': []}
            # The room changes first, so that the slots freed below are not offered to the waitlist.
            connection.execute('UPDATE rooms SET active = ? WHERE id = ?', (int(active), room_id))
            changed = empty_room(connection, self.settings, actor, row, [] if active else self._upcoming(connection, row),
                                 lambda b: ('ROOM_DEACTIVATED', f"{row['name']} was taken out of service"))
            record(connection, self.settings, actor, 'ROOM_ACTIVATED' if active else 'ROOM_DEACTIVATED', 'room', room_id,
                   {'active': not active}, {'active': active, **changed})
            settle_waitlist(connection, self.settings, actor, room_row(connection, room_id))
            return {'room': room_json(room_row(connection, room_id), self.settings), **changed}
