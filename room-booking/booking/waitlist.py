"""Waitlist for busy slots (BR-22). When a slot frees, the first person waiting gets 30 minutes to claim it.

While an offer is open, other people can still book the slot directly: the offer is a head start, not a hold."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import audit
from .config import DEFAULT_TZ
from .db import new_id
from .errors import conflict, forbidden, not_found, rule, unknown_fields, validation
from .notifications import notify
from .rooms import clash, room_row, slot_problem
from .timeutil import iso_utc, parse_date, parse_time, to_text

OFFER_MINUTES = 30


def entry_json(row, room_name=None):
    return {'id': row['id'], 'roomId': row['room_id'], 'roomName': room_name, 'userId': row['user_id'], 'date': row['date'],
            'start': to_text(row['start_min']), 'end': to_text(row['end_min']), 'status': row['status'], 'position': row['seq'],
            'offeredUntil': row['offered_until'], 'bookingId': row['booking_id'], 'createdAt': row['created_at']}


def office_time(iso):
    """VIEW-10: times people read are office time, like the header clock, never UTC."""
    return datetime.fromisoformat(iso).astimezone(ZoneInfo(DEFAULT_TZ)).strftime('%H:%M')


def offer_free_slots(connection, settings, room_id, day):
    """Offer each newly free waitlisted slot of this room and day to the first person in line for it."""
    room = room_row(connection, room_id)
    now = settings.clock.now()
    offered = []
    waiting = connection.execute("SELECT * FROM waitlist WHERE room_id = ? AND date = ? AND status = 'waiting' ORDER BY seq",
                                 (room_id, day)).fetchall()
    for entry in waiting:
        if clash(connection, room, day, entry['start_min'], entry['end_min']) is not None:
            continue
        open_offer = connection.execute("SELECT 1 FROM waitlist WHERE room_id = ? AND date = ? AND status = 'offered' "
                                        "AND start_min < ? AND end_min > ?", (room_id, day, entry['end_min'], entry['start_min'])).fetchone()
        if open_offer:
            continue
        until = iso_utc(now + timedelta(minutes=OFFER_MINUTES))
        connection.execute("UPDATE waitlist SET status = 'offered', offered_until = ? WHERE id = ?", (until, entry['id']))
        notify(connection, settings, [entry['user_id']], 'WAITLIST_OFFER', None, f"{room['name']} is free",
               f"{room['name']} on {day} {to_text(entry['start_min'])}-{to_text(entry['end_min'])} is free. Claim it in your waitlist "
               f"before {office_time(until)}.", mandatory=True)                       # VIEW-10, NOTIF-06
        offered.append(entry['id'])
    return offered


def expire_offers(connection, settings):
    now = iso_utc(settings.clock.now())
    expired = connection.execute("SELECT * FROM waitlist WHERE status = 'offered' AND offered_until < ?", (now,)).fetchall()
    for entry in expired:
        connection.execute("UPDATE waitlist SET status = 'expired' WHERE id = ?", (entry['id'],))
    for room_id, day in {(e['room_id'], e['date']) for e in expired}:
        offer_free_slots(connection, settings, room_id, day)
    return [e['id'] for e in expired]


class WaitlistService:
    def __init__(self, store, settings, bookings):
        self.store, self.settings, self.bookings = store, settings, bookings

    def join(self, actor, payload):
        actor.require_write()
        unknown = set(payload) - {'roomId', 'date', 'start', 'end'}
        if unknown:
            raise unknown_fields(unknown)
        day = parse_date(payload.get('date'))
        start, end = parse_time(payload.get('start'), 'start'), parse_time(payload.get('end'), 'end')
        if start >= end or start % 15 or end % 15:
            raise validation('start must be before end, both on 15-minute boundaries', 'end')
        with self.store.write() as connection:
            room = room_row(connection, payload.get('roomId') or '', include_inactive=False)
            problem = slot_problem(connection, room, day, start, end, self.settings.clock.local(room['time_zone']))
            if problem is None:
                raise conflict('SLOT_AVAILABLE', f"{room['name']} is free then; book it directly")
            if problem != 'booked':
                raise rule('SLOT_NOT_BOOKABLE', f"{room['name']} cannot be booked then ({problem})")
            existing = connection.execute("SELECT * FROM waitlist WHERE room_id = ? AND user_id = ? AND date = ? AND start_min = ? "
                                          "AND end_min = ? AND status IN ('waiting','offered')",
                                          (room['id'], actor.id, day.isoformat(), start, end)).fetchone()
            if existing:
                return entry_json(existing, room['name']), False
            seq = connection.execute('SELECT COALESCE(MAX(seq), 0) + 1 FROM waitlist').fetchone()[0]
            entry_id = new_id(connection, 'WL', self.settings)
            connection.execute("INSERT INTO waitlist VALUES (?,?,?,?,?,?,'waiting',?,NULL,NULL,?)",
                               (entry_id, room['id'], actor.id, day.isoformat(), start, end, seq, iso_utc(self.settings.clock.now())))
            row = connection.execute('SELECT * FROM waitlist WHERE id = ?', (entry_id,)).fetchone()
            audit.record(connection, self.settings, actor, 'WAITLIST_JOINED', 'waitlist', entry_id, None, entry_json(row, room['name']))
            return entry_json(row, room['name']), True

    def _own(self, connection, actor, entry_id):
        row = connection.execute('SELECT * FROM waitlist WHERE id = ?', (entry_id,)).fetchone()
        if row is None:
            raise not_found('WAITLIST_ENTRY_NOT_FOUND', 'Waitlist entry not found')
        if not actor.acts_for(row['user_id']):
            raise forbidden('This is not your waitlist entry')
        return row

    def mine(self, actor):
        with self.store.read() as connection:
            rows = connection.execute("SELECT w.*, r.name AS room_name FROM waitlist w JOIN rooms r ON r.id = w.room_id "
                                      "WHERE w.user_id = ? ORDER BY w.date, w.start_min, w.seq", (actor.id,)).fetchall()
            return {'entries': [entry_json(r, r['room_name']) for r in rows]}

    def leave(self, actor, entry_id):
        actor.require_write()
        with self.store.write() as connection:
            row = self._own(connection, actor, entry_id)
            if row['status'] in ('waiting', 'offered'):
                connection.execute("UPDATE waitlist SET status = 'left' WHERE id = ?", (entry_id,))
                audit.record(connection, self.settings, actor, 'WAITLIST_LEFT', 'waitlist', entry_id, {'status': row['status']}, {'status': 'left'})
                if row['status'] == 'offered':
                    offer_free_slots(connection, self.settings, row['room_id'], row['date'])
            return entry_json(connection.execute('SELECT * FROM waitlist WHERE id = ?', (entry_id,)).fetchone())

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
