"""Waitlist for busy slots (BR-22). When a slot frees, the first person waiting gets 30 minutes to claim it.

While an offer is open, other people can still book the slot directly: the offer is a head start, not a hold."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import audit
from .config import DEFAULT_TZ
from .db import new_id
from .errors import AppError, conflict, forbidden, not_found, rule, unknown_fields, validation
from .model import SYSTEM, load_actor
from .notifications import notify
from .paging import page
from .rooms import BLOCKING, dates_text, maintenance_on, room_closed, room_row
from .timeutil import iso_utc, local_dt, parse_date, parse_time, to_text

OFFER_MINUTES = 30
STATUSES = ('waiting', 'offered', 'claimed', 'expired', 'left')
ENTRY_SQL = ('SELECT w.*, r.name AS room_name, r.building_id, u.display_name AS contact_name FROM waitlist w '
             'JOIN rooms r ON r.id = w.room_id JOIN users u ON u.id = w.user_id')


def load_entry(connection, entry_id):
    row = connection.execute(ENTRY_SQL + ' WHERE w.id = ?', (entry_id,)).fetchone()
    if row is None:
        raise not_found('WAITLIST_ENTRY_NOT_FOUND', 'Waitlist entry not found')
    return row


def describe(row):
    return f"{row['room_name']} on {row['date']} {to_text(row['start_min'])}-{to_text(row['end_min'])}"


def entry_json(row):
    """BR-25: the room, the wanted date and time, and the contact person (userId, contactName) who gets the offer."""
    return {'id': row['id'], 'roomId': row['room_id'], 'roomName': row['room_name'], 'buildingId': row['building_id'],
            'userId': row['user_id'], 'contactName': row['contact_name'], 'date': row['date'],
            'start': to_text(row['start_min']), 'end': to_text(row['end_min']), 'status': row['status'], 'position': row['seq'],
            'offeredUntil': row['offered_until'], 'bookingId': row['booking_id'], 'createdAt': row['created_at']}


def office_time(iso):
    """VIEW-10: times people read are office time, like the header clock, never UTC."""
    return datetime.fromisoformat(iso).astimezone(ZoneInfo(DEFAULT_TZ)).strftime('%H:%M')


def can_book(connection, settings, room, entry):
    """BR-26: could the person who waits book this slot now? The booking rules decide, the person's own limits included."""
    from .bookings import BookingService
    person = connection.execute('SELECT * FROM users WHERE id = ?', (entry['user_id'],)).fetchone()
    try:
        BookingService(None, settings)._check(connection, load_actor(connection, person['id']), room, person, entry['date'],
                                              to_text(entry['start_min']), to_text(entry['end_min']), 1, [])
    except AppError:
        return False
    return True


def set_offer(connection, settings, entry_id, status, until, action):
    """An offer made or run out, with its line in the audit log (AUD-01)."""
    before = entry_json(load_entry(connection, entry_id))
    connection.execute('UPDATE waitlist SET status = ?, offered_until = ? WHERE id = ?', (status, until, entry_id))
    audit.record(connection, settings, SYSTEM, action, 'waitlist', entry_id, before, entry_json(load_entry(connection, entry_id)))


def offer_free_slots(connection, settings, room_id, day):
    """Offer each newly free waitlisted slot of this room and day to the first person in line who can book it now."""
    room = room_row(connection, room_id)
    now = settings.clock.now()
    offered = []
    waiting = connection.execute("SELECT * FROM waitlist WHERE room_id = ? AND date = ? AND status = 'waiting' ORDER BY seq",
                                 (room_id, day)).fetchall()
    for entry in waiting:
        open_offer = connection.execute("SELECT 1 FROM waitlist WHERE room_id = ? AND date = ? AND status = 'offered' "
                                        "AND start_min < ? AND end_min > ?", (room_id, day, entry['end_min'], entry['start_min'])).fetchone()
        if open_offer or not can_book(connection, settings, room, entry):
            continue
        until = iso_utc(now + timedelta(minutes=OFFER_MINUTES))
        set_offer(connection, settings, entry['id'], 'offered', until, 'WAITLIST_OFFERED')
        notify(connection, settings, [entry['user_id']], 'WAITLIST_OFFER', None, f"{room['name']} is free",
               f"{room['name']} on {day} {to_text(entry['start_min'])}-{to_text(entry['end_min'])} is free. Claim it in your waitlist "
               f"before {office_time(until)}.", mandatory=True)                       # VIEW-10, NOTIF-06
        offered.append(entry['id'])
    return offered


def settle_waitlist(connection, settings, actor, room):
    """After a room was opened, closed or given other dates (ROOM-05, ROOM-10, ROOM-11): entries for times the room will not
    have are closed, open offers are withdrawn while it takes no bookings, and free slots are offered again when it does."""
    now = settings.clock.local(room['time_zone'])
    days = []
    for row in connection.execute(ENTRY_SQL + " WHERE w.room_id = ? AND w.status IN ('waiting','offered') ORDER BY w.seq", (room['id'],)).fetchall():
        if local_dt(row['date'], row['start_min']) <= now:
            continue
        closed = room_closed(room, parse_date(row['date']), row['end_min'])
        if closed in ('inactive', 'outside-dates'):
            why = f"{room['name']} was taken out of service" if closed == 'inactive' else f"{room['name']} can only be booked {dates_text(room)}"
            status, action, text = 'left', 'WAITLIST_CLOSED', f"Your waitlist entry for {describe(row)} was closed: {why}."
        elif closed and row['status'] == 'offered':
            status, action = 'waiting', 'WAITLIST_OFFER_WITHDRAWN'
            text = f"The offer for {describe(row)} was withdrawn: the room is not available for booking then. You keep your place in line."
        else:
            days.append(row['date'])
            continue
        connection.execute('UPDATE waitlist SET status = ?, offered_until = NULL WHERE id = ?', (status, row['id']))
        audit.record(connection, settings, actor, action, 'waitlist', row['id'], entry_json(row), entry_json(load_entry(connection, row['id'])))
        notify(connection, settings, [row['user_id']], 'WAITLIST_CHANGED', None, 'Your waitlist was changed', text, mandatory=True)
    for day in dict.fromkeys(days):
        offer_free_slots(connection, settings, room['id'], day)


def close_for_user(connection, settings, actor, user):
    """AUTH-06, AUTH-09: who can no longer sign in, or became an auditor, cannot claim an offer, so the next in line gets it."""
    rows = connection.execute(ENTRY_SQL + " WHERE w.user_id = ? AND w.status IN ('waiting','offered') ORDER BY w.seq", (user['id'],)).fetchall()
    for row in rows:
        connection.execute("UPDATE waitlist SET status = 'left', offered_until = NULL WHERE id = ?", (row['id'],))
        audit.record(connection, settings, actor, 'WAITLIST_CLOSED', 'waitlist', row['id'], entry_json(row), entry_json(load_entry(connection, row['id'])))
    for room_id, day in dict.fromkeys((r['room_id'], r['date']) for r in rows if r['status'] == 'offered'):
        offer_free_slots(connection, settings, room_id, day)


def expire_offers(connection, settings):
    now = iso_utc(settings.clock.now())
    expired = connection.execute("SELECT * FROM waitlist WHERE status = 'offered' AND offered_until < ?", (now,)).fetchall()
    for entry in expired:
        set_offer(connection, settings, entry['id'], 'expired', entry['offered_until'], 'WAITLIST_OFFER_EXPIRED')
    for room_id, day in {(e['room_id'], e['date']) for e in expired}:
        offer_free_slots(connection, settings, room_id, day)
    return [e['id'] for e in expired]


class WaitlistService:
    def __init__(self, store, settings, bookings):
        self.store, self.settings, self.bookings = store, settings, bookings

    def _contact(self, connection, actor, user_id):
        """The person who gets the offer: the caller, or someone they may book for (BR-14, BR-25)."""
        if user_id is None:
            return actor.id
        if not isinstance(user_id, str):
            raise validation('userId must be a user ID', 'userId')
        row = connection.execute('SELECT role FROM users WHERE id = ? AND active = 1', (user_id,)).fetchone()
        if row is None or row['role'] == 'auditor':
            raise rule('UNKNOWN_USER', 'The contact person does not exist, is inactive or cannot book', [{'field': 'userId'}])
        if not actor.acts_for(user_id) and not actor.may('waitlist'):
            raise forbidden('You can only wait for yourself or for people who delegated to you')
        return user_id

    def _busy_slot(self, connection, contact, room, date, start_text, end_text):
        """BR-26: (date, start, end) of a slot worth waiting for. The contact person could book it if only it were not
        taken by someone else's booking. The booking rules themselves decide, so that a new rule for bookings holds for the
        waitlist too."""
        day, start, end = parse_date(date).isoformat(), parse_time(start_text, 'start'), parse_time(end_text, 'end')
        person = load_actor(connection, contact)
        organizer = connection.execute('SELECT * FROM users WHERE id = ?', (contact,)).fetchone()
        try:
            self.bookings._check(connection, person, room, organizer, date, start_text, end_text, 1, [])
        except AppError as exc:
            taken = exc.details[0] if exc.code == 'BOOKING_CONFLICT' else {}
            if taken.get('conflictType') == 'booking':
                # The first clash is a booking; another part of the slot may still be the person's own, or under maintenance.
                own = connection.execute(f'SELECT id FROM bookings WHERE room_id = ? AND date = ? AND status IN {BLOCKING} AND organizer_id = ? '
                                         'AND start_min < ? AND end_min > ?', (room['id'], day, contact, end, start)).fetchone()
                if own:
                    raise conflict('ALREADY_YOURS', f"This person already has {room['name']} then", [{'bookingId': own['id']}]) from None
                if maintenance_on(connection, room, day, start, end):
                    raise rule('SLOT_NOT_BOOKABLE', f"There is no waitlist for this time: {room['name']} is under maintenance for part of it",
                               [{'reason': 'BOOKING_CONFLICT'}]) from None
                return day, start, end
            if exc.status == 400:
                raise
            if exc.code not in ('BOOKING_LIMIT_REACHED', 'DAILY_QUOTA_EXCEEDED'):            # those two are only checked for a free slot
                raise rule('SLOT_NOT_BOOKABLE', f'There is no waitlist for this time, because it cannot be booked: {exc.message}',
                           [{'reason': exc.code}]) from None
        raise conflict('SLOT_AVAILABLE', f"{room['name']} is free then; book it directly")

    @staticmethod
    def _same(connection, room_id, user_id, day, start, end):
        return connection.execute("SELECT id FROM waitlist WHERE room_id = ? AND user_id = ? AND date = ? AND start_min = ? "
                                  "AND end_min = ? AND status IN ('waiting','offered')", (room_id, user_id, day, start, end)).fetchone()

    def join(self, actor, payload):
        actor.require_write()
        unknown = set(payload) - {'roomId', 'date', 'start', 'end', 'userId'}
        if unknown:
            raise unknown_fields(unknown)
        with self.store.write() as connection:
            room = room_row(connection, payload.get('roomId') or '', include_inactive=False)
            contact = self._contact(connection, actor, payload.get('userId'))
            day, start, end = self._busy_slot(connection, contact, room, payload.get('date'), payload.get('start'), payload.get('end'))
            existing = self._same(connection, room['id'], contact, day, start, end)
            if existing:
                return entry_json(load_entry(connection, existing['id'])), False
            seq = connection.execute('SELECT COALESCE(MAX(seq), 0) + 1 FROM waitlist').fetchone()[0]
            entry_id = new_id(connection, 'WL', self.settings)
            connection.execute("INSERT INTO waitlist VALUES (?,?,?,?,?,?,'waiting',?,NULL,NULL,?)",
                               (entry_id, room['id'], contact, day, start, end, seq, iso_utc(self.settings.clock.now())))
            row = load_entry(connection, entry_id)
            audit.record(connection, self.settings, actor, 'WAITLIST_JOINED', 'waitlist', entry_id, None, entry_json(row))
            self._tell(connection, actor, [contact], f"{actor.display_name} put you on the waitlist for {describe(row)}.")
            return entry_json(row), True

    def _tell(self, connection, actor, people, text):
        """The contact person learns what someone else did with their entry; nobody is told what they did themselves."""
        notify(connection, self.settings, [p for p in people if p != actor.id], 'WAITLIST_CHANGED', None, 'Your waitlist was changed', text)

    def _own(self, connection, actor, entry_id, manage=False):
        row = load_entry(connection, entry_id)
        if not actor.acts_for(row['user_id']) and not (manage and actor.may('waitlist')):
            raise forbidden('This is not your waitlist entry')
        return row

    def mine(self, actor):
        """BR-26: the caller's entries, and those of the people they act for, whose offers they can claim."""
        people = [actor.id, *sorted(actor.delegators)]
        with self.store.read() as connection:
            rows = connection.execute(f"{ENTRY_SQL} WHERE w.user_id IN ({','.join('?' * len(people))}) ORDER BY w.date, w.start_min, w.seq", people).fetchall()
            return {'entries': [entry_json(r) for r in rows]}

    def everyone(self, actor, status=None, building_id=None, contact=None, limit=None, cursor=None):
        """BR-25: every entry, for facility admins and auditors."""
        if not actor.is_auditor:
            actor.require('waitlist')
        clauses, params = [], []
        if status is not None:
            wanted = [s.strip() for s in status.split(',') if s.strip()]
            if not wanted or set(wanted) - set(STATUSES):
                raise validation(f"status must be among: {', '.join(STATUSES)}", 'status')
            clauses.append(f"w.status IN ({','.join('?' * len(wanted))})"); params += wanted
        if building_id:
            clauses.append('r.building_id = ?'); params.append(building_id)
        if contact:
            clauses.append('w.user_id = ?'); params.append(contact)
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with self.store.read() as connection:
            rows = connection.execute(ENTRY_SQL + where + ' ORDER BY w.date, w.start_min, w.seq', params).fetchall()
            result = page([entry_json(r) for r in rows], limit, cursor, 'entries')
            result['unfilteredTotal'] = connection.execute('SELECT COUNT(*) FROM waitlist').fetchone()[0]          # VIEW-16
            return result

    def update(self, actor, entry_id, payload):
        """BR-25: an admin changes the wanted date, time or contact person of a waiting entry. Its place in line stays."""
        actor.require('waitlist')
        unknown = set(payload) - {'date', 'start', 'end', 'userId'}
        if unknown:
            raise unknown_fields(unknown)
        if not payload:
            raise validation('Give at least one field to change')
        with self.store.write() as connection:
            row = load_entry(connection, entry_id)
            if row['status'] != 'waiting':
                raise conflict('WAITLIST_ENTRY_NOT_WAITING', f"Only a waiting entry can be changed; this one is {row['status']}")
            before = entry_json(row)
            contact = self._contact(connection, actor, payload['userId']) if 'userId' in payload else row['user_id']
            day, start, end = self._busy_slot(connection, contact, room_row(connection, row['room_id']), payload.get('date', before['date']),
                                              payload.get('start', before['start']), payload.get('end', before['end']))
            same = self._same(connection, row['room_id'], contact, day, start, end)
            if same and same['id'] != entry_id:
                raise conflict('ALREADY_WAITING', 'This person already waits for this room and time')
            connection.execute('UPDATE waitlist SET date = ?, start_min = ?, end_min = ?, user_id = ? WHERE id = ?', (day, start, end, contact, entry_id))
            updated = load_entry(connection, entry_id)
            after = entry_json(updated)
            if after != before:
                audit.record(connection, self.settings, actor, 'WAITLIST_UPDATED', 'waitlist', entry_id, before, after)
                self._tell(connection, actor, [contact], f"{actor.display_name} changed your waitlist entry: {describe(updated)}.")
                if contact != row['user_id']:
                    self._tell(connection, actor, [row['user_id']], f"{actor.display_name} took you off the waitlist for {describe(row)}.")
            return after

    def leave(self, actor, entry_id):
        actor.require_write()
        with self.store.write() as connection:
            row = self._own(connection, actor, entry_id, manage=True)
            if row['status'] in ('waiting', 'offered'):
                connection.execute("UPDATE waitlist SET status = 'left' WHERE id = ?", (entry_id,))
                audit.record(connection, self.settings, actor, 'WAITLIST_LEFT', 'waitlist', entry_id, entry_json(row),
                             entry_json(load_entry(connection, entry_id)))
                self._tell(connection, actor, [row['user_id']], f"{actor.display_name} took you off the waitlist for {describe(row)}.")
                if row['status'] == 'offered':
                    offer_free_slots(connection, self.settings, row['room_id'], row['date'])
            return entry_json(load_entry(connection, entry_id))

    def claim(self, actor, entry_id, payload):
        actor.require_write()
        unknown = set(payload) - {'title', 'attendeeCount', 'requestKey', 'private', 'attendees'}
        if unknown:
            raise unknown_fields(unknown)
        with self.store.write() as connection:
            row = self._own(connection, actor, entry_id)
            if row['status'] == 'claimed':
                raise conflict('OFFER_ALREADY_CLAIMED', 'This offer was already claimed', [{'bookingId': row['booking_id']}])
            if row['status'] != 'offered':
                raise conflict('NO_OPEN_OFFER', 'There is no open offer for this waitlist entry')
            if datetime.fromisoformat(row['offered_until']) < self.settings.clock.now():
                raise conflict('OFFER_EXPIRED', 'The 30 minutes to claim this slot have passed')
            booking, _ = self.bookings.create_in(connection, actor, {
                **payload, 'roomId': row['room_id'], 'date': row['date'], 'start': to_text(row['start_min']),
                'end': to_text(row['end_min']), 'organizerId': row['user_id']})
            connection.execute("UPDATE waitlist SET status = 'claimed', booking_id = ? WHERE id = ?", (booking['id'], entry_id))
            audit.record(connection, self.settings, actor, 'WAITLIST_CLAIMED', 'waitlist', entry_id, {'status': 'offered'},
                         {'status': 'claimed', 'bookingId': booking['id']})
            return booking
