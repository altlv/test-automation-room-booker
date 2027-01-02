"""Room bookings: rules BR-01..BR-23, approval, check-in and no-shows (CHK). Rule IDs match REQUIREMENTS.md."""
from datetime import date as Date, timedelta
import hashlib
import json
import re

from . import audit
from .db import new_id
from .errors import AppError, conflict, forbidden, not_found, rule, transition, unknown_fields, validation
from .notifications import notify
from .paging import DEFAULT_LIMIT, MAX_LIMIT, _decode
from .matching import find
from .model import holders
from .rooms import BLOCKING, closure_on, clash, dates_text, free_rooms, longest, off_limits, off_text, opening, room_row, within_dates
from .timeutil import ceil_slot, iso_utc, local_dt, parse_date, parse_time, to_text

TITLE_MAX = 80
NOTE_MAX = 200
MAX_ATTENDEES = 50
CREATE_FIELDS = {'roomId', 'title', 'attendeeCount', 'date', 'start', 'end', 'requestKey', 'private', 'attendees', 'organizerId'}
CHANGE_FIELDS = {'title', 'attendeeCount', 'date', 'start', 'end', 'private', 'attendees'}   # of a series too
MOVE_FIELDS = CHANGE_FIELDS | {'roomId'}                                                     # of one booking (BR-13)
# BR-23: allowed status transitions.
TRANSITIONS = {'pending': {'active', 'rejected', 'cancelled'}, 'active': {'checked_in', 'cancelled', 'released'},
               'checked_in': set(), 'cancelled': set(), 'released': set(), 'rejected': set()}


def required_text(value, field, limit):
    if not isinstance(value, str) or not value.strip():
        raise validation(f'{field} is required and must not be blank', field)
    if len(value.strip()) > limit:
        raise validation(f'{field} must be at most {limit} characters', field)
    return value.strip()


def optional_note(value, field='reason'):
    if value is None:
        return None
    if not isinstance(value, str):
        raise validation(f'{field} must be text', field)
    value = value.strip()
    if len(value) > NOTE_MAX:
        raise validation(f'{field} must be at most {NOTE_MAX} characters', field)
    return value or None


def parse_version(if_match):
    """If-Match: "3", W/"3" or 3. None when absent (BR-19)."""
    if if_match is None:
        return None
    found = re.fullmatch(r'\s*(?:W/)?"?(\d+)"?\s*', if_match)
    if not found:
        raise validation('If-Match must be a version number, e.g. "3"', 'If-Match')
    return int(found.group(1))


def load_row(connection, booking_id):
    row = connection.execute('SELECT * FROM bookings WHERE id = ?', (booking_id,)).fetchone()
    if row is None:
        raise not_found('BOOKING_NOT_FOUND', 'Booking not found')
    return row


def attendee_ids(connection, booking_id):
    return [r[0] for r in connection.execute('SELECT user_id FROM booking_attendees WHERE booking_id = ? ORDER BY user_id', (booking_id,))]


def may_stop(actor, row):
    """BR-24: whoever made the booking may always cancel it or end it sooner, besides those who act for the organizer."""
    return actor.acts_for(row['organizer_id']) or actor.id == row['created_by']


def can_see_details(actor, row, attendees):
    return actor.can_read_all or actor.acts_for(row['organizer_id']) or actor.id in attendees or (row['status'] == 'pending' and actor.may('approvals'))


def readable(entry, actor, waiting):
    """BR-17 for the history and the audit log: a version that was private stays so for whoever could not read it then,
    whatever the booking is now. The permission to read the audit log does not change that (AUTH-08), and the one to approve
    opens only the bookings in `waiting`, those still to be decided."""
    def seen(values):
        if not values or not values.get('private') or actor.can_read_all or actor.acts_for(values.get('organizerId')) or actor.id in values['attendees'] \
                or (values['status'] == 'pending' and entry['entityId'] in waiting):
            return values
        return {k: v for k, v in values.items() if k not in ('title', 'attendees', 'cancelNote')}
    return entry | {'before': seen(entry['before']), 'after': seen(entry['after'])}


def waiting_for(connection, actor):
    """The bookings this person could decide now."""
    return {r['id'] for r in connection.execute("SELECT id FROM bookings WHERE status = 'pending'")} if actor.may('approvals') else set()


def by_whom(actor, row, verb):
    """NOTIF-01: names whoever acted, when it was not the organizer."""
    return '' if actor.id == row['organizer_id'] else f' {verb} by {actor.display_name}.'


def booking_json(connection, row, actor, settings):
    room = connection.execute('SELECT r.name, r.building_id, r.check_in_required, b.time_zone FROM rooms r '
                              'JOIN buildings b ON b.id = r.building_id WHERE r.id = ?', (row['room_id'],)).fetchone()
    organizer = connection.execute('SELECT display_name, anonymized FROM users WHERE id = ?', (row['organizer_id'],)).fetchone()
    booker = connection.execute('SELECT display_name FROM users WHERE id = ?', (row['created_by'],)).fetchone()
    attendees = attendee_ids(connection, row['id'])
    data = {'id': row['id'], 'roomId': row['room_id'], 'roomName': room['name'], 'buildingId': room['building_id'],
            'timeZone': room['time_zone'], 'private': bool(row['private']),
            'organizerId': row['organizer_id'], 'organizerAlias': organizer['display_name'], 'createdBy': row['created_by'],
            'requestedBy': row['requested_by'] or row['created_by'],                              # BR-18
            'createdByName': booker['display_name'],                                              # BR-24
            'attendeeCount': row['attendee_count'], 'date': row['date'], 'start': to_text(row['start_min']), 'end': to_text(row['end_min']),
            'status': row['status'], 'version': row['version'], 'seriesId': row['series_id'],
            'checkInRequired': bool(room['check_in_required']), 'cancelReason': row['cancel_reason'],
            'createdAt': row['created_at'], 'updatedAt': row['updated_at'], 'cancelledAt': row['cancelled_at'],
            'checkedInAt': row['checked_in_at'], 'releasedAt': row['released_at'], 'decidedBy': row['decided_by'], 'decidedAt': row['decided_at']}
    # VIEW-13: the page offers Check in only while CHK-01's window is open, and says when it opens otherwise.
    start = local_dt(row['date'], row['start_min'])
    now = settings.clock.local(room['time_zone'])
    data['checkInOpensAt'] = (start - timedelta(minutes=10)).strftime('%H:%M')
    data['started'] = start <= now
    data['over'] = local_dt(row['date'], row['end_min']) <= now                                   # CAL-04
    data['checkInOpen'] = bool(room['check_in_required']) and row['status'] == 'active' and \
        start - timedelta(minutes=10) <= now <= start + timedelta(minutes=15)
    if row['original_end_min'] is not None:
        data['originalEnd'] = to_text(row['original_end_min'])
    if not row['private'] or can_see_details(actor, row, attendees):
        names = {r['id']: r['display_name'] for r in connection.execute(
            f"SELECT id, display_name FROM users WHERE id IN ({','.join('?' * len(attendees))})", attendees)} if attendees else {}
        data.update(title=row['title'], attendees=[{'id': a, 'displayName': names.get(a, a)} for a in attendees],
                    requestKey=row['request_key'], cancelNote=row['cancel_note'])
    return data


def recipients(connection, row):
    return [row['organizer_id']] + attendee_ids(connection, row['id'])


def describe(row, room_name=None):
    return f"{row['title']} in {room_name or row['room_id']} on {row['date']} {to_text(row['start_min'])}-{to_text(row['end_min'])}"


def room_name(connection, room_id):
    return connection.execute('SELECT name FROM rooms WHERE id = ?', (room_id,)).fetchone()['name']


def snapshot(connection, row):
    return {'status': row['status'], 'version': row['version'], 'organizerId': row['organizer_id'], 'roomId': row['room_id'], 'title': row['title'],
            'date': row['date'], 'start': to_text(row['start_min']), 'end': to_text(row['end_min']),
            'attendeeCount': row['attendee_count'], 'private': bool(row['private']), 'attendees': attendee_ids(connection, row['id']),
            'cancelReason': row['cancel_reason'], 'cancelNote': row['cancel_note']}


def set_status(connection, settings, row, status, **columns):
    if status not in TRANSITIONS[row['status']]:
        raise transition(row['status'], status)
    now = iso_utc(settings.clock.now())
    assignments = {'status': status, 'version': row['version'] + 1, 'updated_at': now, **columns}
    connection.execute(f"UPDATE bookings SET {', '.join(f'{k} = ?' for k in assignments)} WHERE id = ?",
                       (*assignments.values(), row['id']))
    return load_row(connection, row['id'])


def slot_freed(connection, settings, room_id, day):
    from .waitlist import offer_free_slots
    offer_free_slots(connection, settings, room_id, day)


def system_cancel(connection, settings, actor, row, reason, note, also=()):
    """Cancellation by the system or an admin action (ROOM-05, CLOS-03, AUTH-06), with a fixed reason (BR-21)."""
    before = snapshot(connection, row)
    now = iso_utc(settings.clock.now())
    updated = set_status(connection, settings, row, 'cancelled', cancelled_at=now, cancel_reason=reason, cancel_note=note)
    audit.record(connection, settings, actor, 'BOOKING_CANCELLED', 'booking', row['id'], before, snapshot(connection, updated))
    notify(connection, settings, [*recipients(connection, row), *also], 'BOOKING_CANCELLED', row['id'],
           f"Cancelled: {row['title']}", f"{describe(row, room_name(connection, row['room_id']))} was cancelled. {note}{'' if note.endswith('.') else '.'}" + by_whom(actor, row, 'Cancelled'), mandatory=True)
    slot_freed(connection, settings, row['room_id'], row['date'])
    return updated


def empty_room(connection, settings, actor, room, rows, why):
    """ROOM-05, ROOM-10, ROOM-11: the room goes, so its bookings do too. Confirmed ones first, each to the best free room, or
    cancelled when there is none; then the requests nobody approved yet, which are cancelled and name the rooms still free.
    `room` is as it was before, with the name and features people booked; `why(row)` gives (reason code, sentence)."""
    moved, cancelled = [], []
    for row in sorted(rows, key=lambda r: r['status'] == 'pending'):          # stable: by date and time within each group
        code, because = why(row)
        assistant = [r['assistant_id'] for r in connection.execute(
            'SELECT assistant_id FROM delegations WHERE principal_id = ? AND assistant_id = ?', (row['organizer_id'], row['created_by']))]
        free = free_rooms(connection, settings, row, room)
        large = row['attendee_count'] > settings.approval_attendee_threshold                      # BR-18: needs approval anywhere
        # A confirmed booking stays confirmed, so it is not moved to a room where somebody would have to approve it.
        best = next((r for r in free if not r['requires_approval']), None) if row['status'] == 'active' else None
        if best is None:
            names = ', '.join(f"{r['name']} ({r['capacity']} seats{', needs approval' if large or r['requires_approval'] else ''})" for r in free[:3])
            note = f'{because}. ' + (f'Free at that time: {names}. You can book one in Find a room.' if free else
                                     'No other room in the building that is large enough is free at that time. Find a room shows other times.')
            system_cancel(connection, settings, actor, row, code, note, assistant)
            cancelled.append(row['id'])
            continue
        before = snapshot(connection, row)
        connection.execute('UPDATE bookings SET room_id = ?, version = version + 1, updated_at = ? WHERE id = ?',
                           (best['id'], iso_utc(settings.clock.now()), row['id']))
        audit.record(connection, settings, actor, 'BOOKING_UPDATED', 'booking', row['id'], before, snapshot(connection, load_row(connection, row['id'])))
        notify(connection, settings, [*recipients(connection, row), *assistant], 'BOOKING_CHANGED', row['id'], f"Moved to {best['name']}: {row['title']}",
               f"{describe(row, room['name'])} was moved to {best['name']}, same time. {because}. "
               f"{'You have to check in there. ' if best['check_in_required'] and not room['check_in_required'] else ''}"
               'If that room does not suit you, the organizer can choose another one in My bookings.' + by_whom(actor, row, 'Changed'), mandatory=True)
        moved.append(row['id'])
    return {'movedBookings': moved, 'cancelledBookings': cancelled}


class BookingService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    # ---------- validation ----------
    def _organizer(self, connection, actor, organizer_id):
        organizer_id = organizer_id or actor.id
        if not isinstance(organizer_id, str):
            raise validation('organizerId must be a user ID', 'organizerId')
        row = connection.execute('SELECT * FROM users WHERE id = ? AND active = 1', (organizer_id,)).fetchone()
        if row is None or (row['role'] == 'auditor' and organizer_id != actor.id):                # an auditor only reads
            raise rule('UNKNOWN_USER', 'The organizer does not exist, is inactive or cannot book', [{'field': 'organizerId'}])
        if not actor.acts_for(organizer_id):                                                      # BR-14 / AUTH-03
            raise forbidden('You can only book for yourself or for people who delegated to you')
        return row

    def _attendees(self, connection, value, organizer_id):
        if value is None:
            return []
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise validation('attendees must be a list of user IDs', 'attendees')
        cleaned = [v for v in dict.fromkeys(value) if v != organizer_id]
        if len(cleaned) > MAX_ATTENDEES:
            raise validation(f'At most {MAX_ATTENDEES} attendees can be listed', 'attendees')
        for user_id in cleaned:
            if connection.execute('SELECT 1 FROM users WHERE id = ? AND active = 1', (user_id,)).fetchone() is None:
                raise rule('UNKNOWN_USER', 'An attendee does not exist or is inactive',
                            [{'field': 'attendees', 'index': value.index(user_id)}])
        return sorted(cleaned)

    def _check(self, connection, actor, room, organizer, day_text, start_text, end_text, count, attendees, ignore_id=None):
        """Every slot rule. Returns (date, start, end, needs_approval)."""
        s = self.settings
        if not room['active']:
            raise rule('ROOM_INACTIVE', f"{room['name']} is out of service")
        if type(count) is not int or count < 1:
            raise validation('attendeeCount must be a whole number of at least 1', 'attendeeCount')
        if count > room['capacity']:                                                              # BR-04
            raise rule('CAPACITY_EXCEEDED', f"{room['name']} holds {room['capacity']} people, {count} requested")
        if count < len(attendees) + 1:                                                            # BR-16
            raise rule('ATTENDEE_COUNT_TOO_LOW', f'attendeeCount must be at least {len(attendees) + 1}: the organizer plus {len(attendees)} listed attendees')
        day = parse_date(day_text)
        start, end = parse_time(start_text, 'start'), parse_time(end_text, 'end')
        if start % s.slot_minutes or end % s.slot_minutes:                                        # BR-05
            raise validation(f'start and end must be on {s.slot_minutes}-minute boundaries', 'start' if start % s.slot_minutes else 'end')
        if start >= end:                                                                          # BR-06
            raise validation('start must be before end', 'end')
        max_duration = longest(room, s)
        if end - start > max_duration:
            raise rule('DURATION_TOO_LONG', f"Bookings in {room['name']} may last at most {max_duration // 60}h{max_duration % 60:02d}".replace('h00', ' hours'))
        if not within_dates(room, day):                                             # ROOM-10
            raise rule('ROOM_OUTSIDE_DATES', f"{room['name']} can only be booked {dates_text(room)}", [{'activeFrom': room['active_from'], 'activeTo': room['active_to']}])
        if off_limits(room, day, end):                                                            # ROOM-11
            raise rule('ROOM_NOT_BOOKABLE', f"{room['name']} is not available for booking from {off_text(room)}")
        hours = opening(room, day)
        if hours is None:                                                                         # BR-08
            if day.weekday() >= 5:
                raise rule('WEEKEND_NOT_BOOKABLE', f"{room['building_name']} is closed at weekends")
            raise rule('BUILDING_CLOSED', f"{room['building_name']} is closed on {day.strftime('%A')}s")
        if start < hours[0] or end > hours[1]:                                                    # BR-07
            raise rule('OUTSIDE_OPENING_HOURS', f"{room['building_name']} rooms can be booked between {to_text(hours[0])} and {to_text(hours[1])} that day")
        closure = closure_on(connection, room['building_id'], day.isoformat(), start, end)
        if closure is not None:                                                                   # CLOS-02
            raise rule('BUILDING_CLOSED', f"{room['building_name']} is closed: {closure['name']}", [{'closureId': closure['id']}])
        now = s.clock.local(room['time_zone'])
        if local_dt(day, start) <= now:                                                           # BR-09
            raise rule('BOOKING_IN_PAST', 'The booking must start in the future')
        if day > now.date() + timedelta(days=s.horizon_days):
            raise rule('BEYOND_BOOKING_HORIZON', f'Bookings can be made at most {s.horizon_days} days ahead')
        found = clash(connection, room, day.isoformat(), start, end, ignore_id)                   # BR-10 / BR-20 / ROOM-06
        if found is not None:
            what = 'under maintenance' if found['conflictType'] == 'maintenance' else 'already booked'
            raise conflict('BOOKING_CONFLICT', f"{room['name']} is {what} {found['start']}-{found['end']}", [found])
        if organizer['role'] != 'admin':                                                          # BR-15
            self._quota(connection, organizer, day, end - start, ignore_id)
        needs_approval = bool(room['requires_approval']) or count > s.approval_attendee_threshold  # BR-18
        return day.isoformat(), start, end, needs_approval

    def _quota(self, connection, organizer, day, minutes, ignore_id):
        s = self.settings
        rows = connection.execute(
            "SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id JOIN buildings bl ON bl.id = r.building_id "
            "WHERE b.organizer_id = ? AND b.status IN ('pending','active','checked_in','released') AND b.id IS NOT ? AND b.date >= ?",
            (organizer['id'], ignore_id, (day - timedelta(days=s.horizon_days + 2)).isoformat())).fetchall()
        future = [r for r in rows if r['status'] in BLOCKING and local_dt(r['date'], r['start_min']) > s.clock.local(r['time_zone'])]
        if len(future) >= s.quota_active_bookings:
            raise rule('BOOKING_LIMIT_REACHED', f'{organizer["display_name"]} already holds {len(future)} upcoming bookings; the limit is {s.quota_active_bookings}')
        used = sum(r['end_min'] - r['start_min'] for r in rows if r['date'] == day.isoformat())
        if used + minutes > s.quota_daily_minutes:
            raise rule('DAILY_QUOTA_EXCEEDED', f'{organizer["display_name"]} has {used // 60}h{used % 60:02d} booked on {day.isoformat()}; '
                                               f'the daily limit is {s.quota_daily_minutes // 60}h{s.quota_daily_minutes % 60:02d}',
                       [{'bookedMinutes': used, 'requestedMinutes': minutes, 'limitMinutes': s.quota_daily_minutes}])

    # ---------- create ----------
    def create(self, actor, payload):
        actor.require_write()
        with self.store.write() as connection:
            return self.create_in(connection, actor, payload)

    def create_in(self, connection, actor, payload, series_id=None):
        unknown = sorted(set(payload) - CREATE_FIELDS)                                            # API-08
        if unknown:
            raise unknown_fields(unknown)
        key = payload.get('requestKey')
        if not isinstance(key, str) or not key.strip():                                           # BR-11
            raise validation('requestKey is required and must be a non-empty string', 'requestKey')
        room_id = payload.get('roomId')
        if not isinstance(room_id, str) or not room_id.strip():
            raise validation('roomId is required', 'roomId')
        title = required_text(payload.get('title'), 'title', TITLE_MAX)                           # BR-02
        private = payload.get('private', False)
        if not isinstance(private, bool):
            raise validation('private must be true or false', 'private')
        existing = connection.execute('SELECT * FROM bookings WHERE request_key = ?', (key,)).fetchone()
        organizer = self._organizer(connection, actor, payload.get('organizerId'))
        attendees = self._attendees(connection, payload.get('attendees'), organizer['id'])
        fingerprint = hashlib.sha256(json.dumps([room_id, title, payload.get('attendeeCount'), payload.get('date'), payload.get('start'),
                                                 payload.get('end'), private, attendees, organizer['id']]).encode()).hexdigest()
        if existing is not None:
            if existing['fingerprint'] != fingerprint or existing['created_by'] != actor.id:
                raise conflict('IDEMPOTENCY_KEY_REUSED', 'This requestKey was already used for a different booking')
            return booking_json(connection, existing, actor, self.settings), False
        room = room_row(connection, room_id)                                                     # BR-01
        day, start, end, needs_approval = self._check(connection, actor, room, organizer, payload.get('date'), payload.get('start'),
                                                      payload.get('end'), payload.get('attendeeCount'), attendees)
        now = iso_utc(self.settings.clock.now())
        booking_id = new_id(connection, 'BK', self.settings)
        status = 'pending' if needs_approval else 'active'
        connection.execute(
            'INSERT INTO bookings (id, room_id, organizer_id, created_by, requested_by, title, private, attendee_count, date, start_min, end_min, '
            'request_key, fingerprint, status, series_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (booking_id, room_id, organizer['id'], actor.id, actor.id, title, int(private), payload['attendeeCount'], day, start, end, key,
             fingerprint, status, series_id, now, now))
        connection.executemany('INSERT INTO booking_attendees VALUES (?, ?)', [(booking_id, a) for a in attendees])
        row = load_row(connection, booking_id)
        audit.record(connection, self.settings, actor, 'BOOKING_CREATED', 'booking', booking_id, None, snapshot(connection, row))
        text = describe(row, room['name'])
        if status == 'pending':
            notify(connection, self.settings, [organizer['id']], 'BOOKING_PENDING', booking_id, f'Waiting for approval: {title}',
                   f'{text} needs approval from facilities.' + by_whom(actor, row, 'Requested'))
            notify(connection, self.settings, holders(connection, 'approvals'), 'BOOKING_PENDING', booking_id, f'Approval needed: {title}',
                   f"{text}, organized by {organizer['display_name']}, needs approval.")
        else:
            notify(connection, self.settings, recipients(connection, row), 'BOOKING_CREATED', booking_id, f'Booked: {title}',
                   f'{text} is booked.' + by_whom(actor, row, 'Booked'))
        return booking_json(connection, row, actor, self.settings), True

    # ---------- change ----------
    def _editable(self, connection, actor, booking_id, if_match, verb, allowed=None):
        actor.require_write()
        row = load_row(connection, booking_id)
        if not (allowed or (lambda a, r: a.acts_for(r['organizer_id'])))(actor, row):             # AUTH-03
            raise forbidden(f'Only the organizer, their delegates or facility admins can {verb} this booking')
        self._same_version(row, if_match)
        return row

    @staticmethod
    def _same_version(row, if_match):
        expected = parse_version(if_match)
        if expected is not None and expected != row['version']:                                   # BR-19
            raise AppError(412, 'PRECONDITION_FAILED', 'The booking was changed by someone else; reload it and try again',
                           [{'currentVersion': row['version']}])

    def update(self, actor, booking_id, changes, if_match=None):
        with self.store.write() as connection:
            return self.update_in(connection, actor, booking_id, changes, if_match)

    def update_in(self, connection, actor, booking_id, changes, if_match=None):
        unknown = sorted(set(changes) - MOVE_FIELDS)
        if unknown:
            raise unknown_fields(unknown)                                                      # API-08, as on create
        if not changes:
            raise validation('Give at least one of: ' + ', '.join(sorted(MOVE_FIELDS)))
        row = self._editable(connection, actor, booking_id, if_match, 'change')
        if row['status'] == 'cancelled':                                                          # BR-13
            raise conflict('BOOKING_CANCELLED', 'A cancelled booking cannot be changed')
        if row['status'] not in ('pending', 'active'):
            if row['status'] == 'checked_in':
                raise conflict('BOOKING_ALREADY_STARTED', 'A booking that has started cannot be changed')
            raise transition(row['status'], 'changed')
        room = room_row(connection, row['room_id'])
        if local_dt(row['date'], row['start_min']) <= self.settings.clock.local(room['time_zone']):
            raise conflict('BOOKING_ALREADY_STARTED', 'A booking that has started cannot be changed')
        old_room, room = room, room_row(connection, changes.get('roomId', row['room_id']))
        before = snapshot(connection, row)
        title = required_text(changes.get('title', row['title']), 'title', TITLE_MAX)
        private = changes.get('private', bool(row['private']))
        if not isinstance(private, bool):
            raise validation('private must be true or false', 'private')
        organizer = connection.execute('SELECT * FROM users WHERE id = ?', (row['organizer_id'],)).fetchone()
        attendees = self._attendees(connection, changes['attendees'], row['organizer_id']) if 'attendees' in changes else before['attendees']
        merged = {'date': row['date'], 'start': to_text(row['start_min']), 'end': to_text(row['end_min']), 'attendeeCount': row['attendee_count']}
        merged.update({k: changes[k] for k in ('date', 'start', 'end', 'attendeeCount') if k in changes})
        day, start, end, needs_approval = self._check(connection, actor, room, organizer, merged['date'], merged['start'], merged['end'],
                                                      merged['attendeeCount'], attendees, ignore_id=booking_id)
        moved = (room['id'], day, start, end) != (row['room_id'], row['date'], row['start_min'], row['end_min'])
        status = row['status']
        limit = self.settings.approval_attendee_threshold
        # BR-18: as if it were made that large. Also when it was already above a limit lowered since, and nobody approved it.
        grown = merged['attendeeCount'] > limit and (row['attendee_count'] <= limit or (
            merged['attendeeCount'] > row['attendee_count'] and row['decided_by'] is None))
        if needs_approval and (moved or grown) and status == 'active':
            status = 'pending'          # open question 3: a new time needs new approval
        elif not needs_approval and status == 'pending':
            status = 'active'
        # BR-18: a change that needs approval is a request of whoever made it, and they do not approve it themself.
        asks = status == 'pending' and (moved or row['status'] == 'active' or merged['attendeeCount'] != row['attendee_count'])
        connection.execute('UPDATE bookings SET requested_by=?, room_id=?, title=?, private=?, attendee_count=?, date=?, start_min=?, end_min=?, status=?, '
                           'version=version+1, updated_at=?, reminder_sent=CASE WHEN ? THEN 0 ELSE reminder_sent END WHERE id=?',
                           (actor.id if asks else row['requested_by'], room['id'], title, int(private), merged['attendeeCount'], day, start, end, status, iso_utc(self.settings.clock.now()),
                            int(moved), booking_id))
        connection.execute('DELETE FROM booking_attendees WHERE booking_id = ?', (booking_id,))
        connection.executemany('INSERT INTO booking_attendees VALUES (?, ?)', [(booking_id, a) for a in attendees])
        updated = load_row(connection, booking_id)
        after = snapshot(connection, updated)
        audit.record(connection, self.settings, actor, 'BOOKING_UPDATED', 'booking', booking_id, before, after)
        old = f"{before['date']} {before['start']}-{before['end']}"
        new = f"{after['date']} {after['start']}-{after['end']}"
        if room['id'] != old_room['id']:
            old, new = f"{old_room['name']}, {old}", f"{room['name']}, {new}"
            body = f'{title} moved from {old} to {new}.'
        else:
            body = f'{title} in {room["name"]} moved from {old} to {new}.' if moved else f'{title} in {room["name"]} on {new} was updated.'
        if status == 'pending' and row['status'] == 'active':
            body += ' It needs approval.'
        body += by_whom(actor, row, 'Changed')
        notify(connection, self.settings, [row['organizer_id']] + attendees, 'BOOKING_CHANGED', booking_id, f'Changed: {title}', body)
        # Whoever was taken off reads what they knew, never a title that is private to the others now (BR-17).
        notify(connection, self.settings, sorted(set(before['attendees']) - set(attendees)), 'BOOKING_CHANGED', booking_id,
               f"No longer invited: {before['title']}", f"{describe(row, old_room['name'])}: you are no longer invited." + by_whom(actor, row, 'Changed'))
        if status == 'pending' and row['status'] == 'active':
            notify(connection, self.settings, holders(connection, 'approvals'), 'BOOKING_PENDING', booking_id, f'Approval needed: {title}', body)
        if moved:
            slot_freed(connection, self.settings, row['room_id'], row['date'])
        return booking_json(connection, updated, actor, self.settings)

    def cancel(self, actor, booking_id, note=None, if_match=None):
        with self.store.write() as connection:
            return self.cancel_in(connection, actor, booking_id, note, if_match)

    def cancel_in(self, connection, actor, booking_id, note=None, if_match=None):
        note = optional_note(note)                                                                # BR-21
        row = load_row(connection, booking_id)
        if row['status'] == 'cancelled':                                                          # BR-12: repeat is harmless
            if not may_stop(actor, row) and not actor.can_read_all:
                raise forbidden('Only the organizer, whoever made the booking, delegates or facility admins can cancel this booking')
            return booking_json(connection, row, actor, self.settings)
        row = self._editable(connection, actor, booking_id, if_match, 'cancel', allowed=may_stop)
        room = room_row(connection, row['room_id'])
        if row['status'] == 'checked_in' or (row['status'] == 'active' and
                                             local_dt(row['date'], row['start_min']) <= self.settings.clock.local(room['time_zone'])):
            raise conflict('BOOKING_ALREADY_STARTED', 'A booking that has started cannot be cancelled')
        before = snapshot(connection, row)
        updated = set_status(connection, self.settings, row, 'cancelled', cancelled_at=iso_utc(self.settings.clock.now()),
                             cancel_reason='USER_CANCELLED', cancel_note=note)
        audit.record(connection, self.settings, actor, 'BOOKING_CANCELLED', 'booking', booking_id, before, snapshot(connection, updated))
        notify(connection, self.settings, recipients(connection, row), 'BOOKING_CANCELLED', booking_id, f"Cancelled: {row['title']}",
               f"{describe(row, room['name'])} was cancelled by {actor.display_name}." + (f' Reason: {note}' if note else ''))
        slot_freed(connection, self.settings, row['room_id'], row['date'])
        return booking_json(connection, updated, actor, self.settings)

    def other_rooms(self, actor, booking_id):
        """BR-13: up to 3 rooms this booking could move to at the same time."""
        with self.store.read() as connection:
            row = self._editable(connection, actor, booking_id, None, 'change')
            return {'rooms': [{'roomId': r['id'], 'roomName': r['name'], 'capacity': r['capacity'], 'requiresApproval': bool(r['requires_approval'])}
                              for r in free_rooms(connection, self.settings, row)[:3]]}

    # ---------- approval (BR-18) ----------
    def decide(self, actor, booking_id, approve, reason=None, if_match=None):
        actor.require('approvals')
        reason = optional_note(reason)
        if not approve and not reason:
            raise validation('A reason is required when rejecting', 'reason')
        with self.store.write() as connection:
            row = load_row(connection, booking_id)
            self._same_version(row, if_match)          # the request the approver read, not one changed since
            if approve and actor.role != 'admin' and actor.id in (row['organizer_id'], row['created_by'], row['requested_by']):
                raise forbidden('Somebody else has to approve your own request')
            room = room_row(connection, row['room_id'])
            if approve and row['status'] == 'pending' and local_dt(row['date'], row['start_min']) <= self.settings.clock.local(room['time_zone']):
                raise conflict('BOOKING_ALREADY_STARTED', 'This request was not approved before its start, so it has lapsed')
            return self._decide(connection, actor, row, approve, reason)

    def _decide(self, connection, actor, row, approve, reason):
        before = snapshot(connection, row)
        now = iso_utc(self.settings.clock.now())
        if approve:
            updated = set_status(connection, self.settings, row, 'active', decided_by=actor.id, decided_at=now)
        else:
            updated = set_status(connection, self.settings, row, 'rejected', decided_by=actor.id, decided_at=now,
                                 cancel_reason='APPROVAL_REJECTED', cancel_note=reason)
        audit.record(connection, self.settings, actor, 'BOOKING_APPROVED' if approve else 'BOOKING_REJECTED', 'booking', row['id'],
                     before, snapshot(connection, updated))
        text = describe(row, room_name(connection, row['room_id']))
        if approve:
            notify(connection, self.settings, recipients(connection, row), 'BOOKING_APPROVED', row['id'], f"Approved: {row['title']}",
                   f'{text} was approved.' + by_whom(actor, row, 'Approved'))
        else:
            notify(connection, self.settings, recipients(connection, row), 'BOOKING_REJECTED', row['id'], f"Rejected: {row['title']}",
                   f'{text} was rejected. Reason: {reason}' + ('' if actor.via == 'system' else '.' * (reason[-1] not in '.!?') + by_whom(actor, row, 'Rejected')))
            slot_freed(connection, self.settings, row['room_id'], row['date'])
        return booking_json(connection, updated, actor, self.settings)

    # ---------- check-in (CHK) ----------
    def check_in(self, actor, booking_id):
        actor.require_write()
        with self.store.write() as connection:
            row = load_row(connection, booking_id)
            if not (actor.acts_for(row['organizer_id']) or actor.id in attendee_ids(connection, booking_id)):
                raise forbidden('Only the organizer, attendees, their delegates or facility admins can check in')
            if row['status'] == 'checked_in':
                return booking_json(connection, row, actor, self.settings)
            room = room_row(connection, row['room_id'])
            if not room['check_in_required']:                                                     # CHK-04
                raise rule('CHECK_IN_NOT_REQUIRED', f"{room['name']} does not use check-in")
            if row['status'] != 'active':
                raise transition(row['status'], 'checked_in')
            now = self.settings.clock.local(room['time_zone'])
            start = local_dt(row['date'], row['start_min'])
            if now < start - timedelta(minutes=10):
                raise rule('CHECK_IN_NOT_OPEN', 'Check-in opens 10 minutes before the start')
            if now > start + timedelta(minutes=15):
                raise rule('CHECK_IN_CLOSED', 'Check-in closed 15 minutes after the start')
            before = snapshot(connection, row)
            updated = set_status(connection, self.settings, row, 'checked_in', checked_in_at=iso_utc(self.settings.clock.now()))
            audit.record(connection, self.settings, actor, 'BOOKING_CHECKED_IN', 'booking', booking_id, before, snapshot(connection, updated))
            return booking_json(connection, updated, actor, self.settings)

    def end_early(self, actor, booking_id):
        """CHK-03: free the rest of a booking that has started, from the next 15-minute boundary."""
        actor.require_write()
        with self.store.write() as connection:
            row = load_row(connection, booking_id)
            if not (may_stop(actor, row) or actor.id in attendee_ids(connection, booking_id)):
                raise forbidden('Only the organizer, whoever made the booking, attendees, delegates or facility admins can end this meeting')
            if row['status'] not in ('active', 'checked_in'):
                raise transition(row['status'], 'ended')
            room = room_row(connection, row['room_id'])
            now = self.settings.clock.local(room['time_zone'])
            if row['status'] == 'active' and local_dt(row['date'], row['start_min']) > now:
                raise conflict('BOOKING_NOT_STARTED', 'This booking has not started yet; cancel it instead')
            now_min = (now - local_dt(row['date'], 0)).total_seconds() // 60
            new_end = int(max(row['start_min'] + self.settings.slot_minutes, ceil_slot(int(now_min), self.settings.slot_minutes)))
            if new_end >= row['end_min']:
                return booking_json(connection, row, actor, self.settings)
            before = snapshot(connection, row)
            if row['status'] == 'active' and room['check_in_required']:
                # Somebody was there to end it, so it must not be released as a no-show later.
                set_status(connection, self.settings, row, 'checked_in', checked_in_at=iso_utc(self.settings.clock.now()))
            connection.execute('UPDATE bookings SET end_min = ?, original_end_min = COALESCE(original_end_min, end_min), version = version + 1, '
                               'updated_at = ? WHERE id = ?', (new_end, iso_utc(self.settings.clock.now()), booking_id))
            updated = load_row(connection, booking_id)
            audit.record(connection, self.settings, actor, 'BOOKING_ENDED_EARLY', 'booking', booking_id, before, snapshot(connection, updated))
            if actor.id != row['organizer_id']:                                                   # CHK-03, NOTIF-01
                notify(connection, self.settings, [row['organizer_id']], 'BOOKING_CHANGED', booking_id, f"Ended: {row['title']}",
                       f"{describe(row, room['name'])} was ended by {actor.display_name}; the room is free from {to_text(new_end)}.")
            slot_freed(connection, self.settings, row['room_id'], row['date'])
            return booking_json(connection, updated, actor, self.settings)

    # ---------- reads ----------
    def get(self, actor, booking_id):
        with self.store.read() as connection:
            return booking_json(connection, load_row(connection, booking_id), actor, self.settings)

    def history(self, actor, booking_id):
        """CAL-06: every change, for people allowed to see the booking's details."""
        with self.store.read() as connection:
            row = load_row(connection, booking_id)
            if row['private'] and not can_see_details(actor, row, attendee_ids(connection, booking_id)):
                raise forbidden('This booking is private')
            return {'bookingId': booking_id, 'entries': [readable(e, actor, waiting_for(connection, actor)) for e in audit.query(connection, entity='booking', entity_id=booking_id)]}

    @staticmethod
    def _searchable(connection, actor, rest, params):
        """SRCH-08: (id, text) per booking: room, organizer, booker, and the title only for those who may read it (BR-17)."""
        names = {r['id']: r['display_name'] for r in connection.execute('SELECT id, display_name FROM users')}
        entries = []
        for b in connection.execute(f'SELECT b.id, b.title, b.private, b.status, b.organizer_id, b.created_by, r.name AS room_name {rest}', params).fetchall():
            title = b['title'] if not b['private'] or can_see_details(actor, b, attendee_ids(connection, b['id'])) else ''
            entries.append((b['id'], f"{title} {b['room_name']} {names[b['organizer_id']]} {names[b['created_by']]}"))
        return entries

    def list(self, actor, date=None, date_from=None, date_to=None, room_id=None, building_id=None, organizer=None,
             status=None, mine=False, series_id=None, limit=None, cursor=None, q=None):
        clauses, params = [], []
        own, own_params = '1 = 1', []
        if date is not None:
            clauses.append('b.date = ?'); params.append(parse_date(date).isoformat())
        if date_from is not None:
            clauses.append('b.date >= ?'); params.append(parse_date(date_from, 'from').isoformat())
        if date_to is not None:
            clauses.append('b.date <= ?'); params.append(parse_date(date_to, 'to').isoformat())
        if room_id is not None:
            clauses.append('b.room_id = ?'); params.append(room_id)
        if building_id is not None:
            clauses.append('r.building_id = ?'); params.append(building_id)
        if series_id is not None:
            clauses.append('b.series_id = ?'); params.append(series_id)
        if organizer is not None:
            clauses.append('(b.organizer_id = ? OR b.organizer_id = (SELECT id FROM users WHERE username = ?))'); params += [organizer.strip()] * 2
        if status is not None:
            statuses = [s.strip() for s in status.split(',') if s.strip()]
            if not statuses or set(statuses) - set(TRANSITIONS):
                raise validation(f"status must be among: {', '.join(TRANSITIONS)}", 'status')
            clauses.append(f"b.status IN ({','.join('?' * len(statuses))})"); params += statuses
        if mine:
            ids = [actor.id, *sorted(actor.delegators)]
            marks = ','.join('?' * len(ids))
            own = f'(b.organizer_id IN ({marks}) OR b.created_by = ? OR b.id IN (SELECT booking_id FROM booking_attendees WHERE user_id = ?))'
            own_params = ids + [actor.id, actor.id]
            clauses.append(own); params += own_params
        limit = DEFAULT_LIMIT if limit is None else limit
        if not 1 <= limit <= MAX_LIMIT:
            raise validation(f'limit must be between 1 and {MAX_LIMIT}', 'limit')
        offset = _decode(cursor) if cursor else 0
        where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with self.store.read() as connection:
            base = f'FROM bookings b JOIN rooms r ON r.id = b.room_id {where}'
            order = 'ORDER BY b.date, b.start_min, r.name, b.id'
            similar = False
            if q is None:
                total = connection.execute(f'SELECT COUNT(*) {base}', params).fetchone()[0]
                rows = connection.execute(f'SELECT b.* {base} {order} LIMIT ? OFFSET ?', params + [limit, offset]).fetchall()
            else:
                found, similar = find(self._searchable(connection, actor, f'{base} {order}', params), q)
                total, rows = len(found), [load_row(connection, i) for i in found[offset:offset + limit]]
            everything = connection.execute(f'SELECT COUNT(*) FROM bookings b WHERE {own}', own_params).fetchone()[0]          # VIEW-16
            items = [booking_json(connection, r, actor, self.settings) for r in rows]
        import base64
        more = offset + limit < total
        return {'bookings': items, 'total': total, 'unfilteredTotal': everything, 'similar': similar,
                'nextCursor': base64.urlsafe_b64encode(f'o:{offset + limit}'.encode()).decode() if more else None}


def release_due(connection, settings):
    """CHK-02: release active bookings in check-in rooms not checked in 15 minutes after start. Idempotent."""
    from .model import SYSTEM
    released = []
    for row in connection.execute("SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id "
                                  "JOIN buildings bl ON bl.id = r.building_id WHERE b.status = 'active' AND r.check_in_required = 1 "
                                  "ORDER BY b.date, b.start_min").fetchall():
        if local_dt(row['date'], row['start_min']) + timedelta(minutes=15) > settings.clock.local(row['time_zone']):
            continue
        before = snapshot(connection, row)
        updated = set_status(connection, settings, row, 'released', released_at=iso_utc(settings.clock.now()), cancel_reason='NO_SHOW')
        audit.record(connection, settings, SYSTEM, 'BOOKING_RELEASED', 'booking', row['id'], before, snapshot(connection, updated))
        notify(connection, settings, recipients(connection, row), 'BOOKING_RELEASED', row['id'], f"Released: {row['title']}",
               f"{describe(row, room_name(connection, row['room_id']))} was released because nobody checked in.", mandatory=True)
        slot_freed(connection, settings, row['room_id'], row['date'])
        released.append(row['id'])
    return released


def reject_stale_pending(connection, settings):
    """BR-18: a request that nobody decided by its start is rejected."""
    from .model import SYSTEM
    rejected = []
    for row in connection.execute("SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id "
                                  "JOIN buildings bl ON bl.id = r.building_id WHERE b.status = 'pending'").fetchall():
        if local_dt(row['date'], row['start_min']) > settings.clock.local(row['time_zone']):
            continue
        BookingService(None, settings)._decide(connection, SYSTEM, row, False, 'Nobody decided before it was due to start')
        rejected.append(row['id'])
    return rejected


def send_reminders(connection, settings):
    """NOTIF-02: remind the organizer 15 minutes before start."""
    sent = []
    for row in connection.execute("SELECT b.*, bl.time_zone, r.name AS room_name, r.check_in_required FROM bookings b JOIN rooms r ON r.id = b.room_id "
                                  "JOIN buildings bl ON bl.id = r.building_id WHERE b.status = 'active' AND b.reminder_sent = 0").fetchall():
        start = local_dt(row['date'], row['start_min'])
        now = settings.clock.local(row['time_zone'])
        if not (now < start <= now + timedelta(minutes=15)):
            continue
        connection.execute('UPDATE bookings SET reminder_sent = 1 WHERE id = ?', (row['id'],))
        notify(connection, settings, [row['organizer_id']], 'BOOKING_REMINDER', row['id'], f"Starting soon: {row['title']}",
               f"{describe(row, row['room_name'])} starts at {to_text(row['start_min'])}."
               # NOTIF-06: say when check-in opens (CHK-01), since the reminder comes 5 minutes before that.
               + (f" Check-in opens at {to_text(row['start_min'] - 10)} in My bookings." if row['check_in_required'] else ''))
        sent.append(row['id'])
    return sent


def anonymize_old(connection, settings):
    """NFR-13: bookings older than 12 months lose title and attendees; deactivated users become "Former user" after 30 days."""
    from .model import SYSTEM
    today = settings.clock.local('UTC').date()
    cutoff = Date(today.year - 1, today.month, min(today.day, 28)).isoformat()
    changed = []
    for row in connection.execute('SELECT * FROM bookings WHERE date < ? AND anonymized = 0', (cutoff,)).fetchall():
        connection.execute("UPDATE bookings SET title = 'Anonymized booking', cancel_note = NULL, anonymized = 1 WHERE id = ?", (row['id'],))
        connection.execute('DELETE FROM booking_attendees WHERE booking_id = ?', (row['id'],))
        changed.append(row['id'])
    limit = iso_utc(settings.clock.now() - timedelta(days=30))
    for user in connection.execute('SELECT id FROM users WHERE active = 0 AND anonymized = 0 AND deactivated_at <= ?', (limit,)).fetchall():
        connection.execute("UPDATE users SET display_name = 'Former user', anonymized = 1 WHERE id = ?", (user['id'],))
        changed.append(user['id'])
    if changed:
        audit.record(connection, settings, SYSTEM, 'DATA_ANONYMIZED', 'system', None, None, {'ids': changed})
    return changed
