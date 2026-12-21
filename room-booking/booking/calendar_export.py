"""iCalendar output (CAL-05): one booking, or a private per-user feed."""
from datetime import datetime, timedelta, timezone

from .bookings import booking_json
from .errors import not_found
from .model import load_actor


def _escape(text):
    return str(text).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def _event(booking, stamp):
    day = booking['date'].replace('-', '')
    start, end = booking['start'].replace(':', '') + '00', booking['end'].replace(':', '') + '00'
    summary = booking.get('title', 'Private booking')
    status = {'cancelled': 'CANCELLED', 'rejected': 'CANCELLED', 'released': 'CANCELLED', 'pending': 'TENTATIVE'}.get(booking['status'], 'CONFIRMED')
    return ['BEGIN:VEVENT', f"UID:{booking['id']}@room-booking.demo", f'DTSTAMP:{stamp}',
            f"DTSTART;TZID={booking['timeZone']}:{day}T{start}", f"DTEND;TZID={booking['timeZone']}:{day}T{end}",
            f'SUMMARY:{_escape(summary)}', f"LOCATION:{_escape(booking['roomName'])}", f'STATUS:{status}',
            f"SEQUENCE:{booking['version']}", 'END:VEVENT']


def _calendar(events, name):
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Room Booking demo//EN', 'CALSCALE:GREGORIAN', f'X-WR-CALNAME:{_escape(name)}']
    for event in events:
        lines += event
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


def booking_ics(connection, settings, actor, row):
    stamp = settings.clock.now().strftime('%Y%m%dT%H%M%SZ')
    booking = booking_json(connection, row, actor, settings)
    return _calendar([_event(booking, stamp)], booking.get('title', 'Booking'))


def feed_ics(connection, settings, feed_token):
    user = connection.execute('SELECT id FROM users WHERE feed_token = ? AND active = 1', (feed_token,)).fetchone()
    if user is None:
        raise not_found('FEED_NOT_FOUND', 'Unknown calendar feed')
    actor = load_actor(connection, user['id'])
    since = (settings.clock.now().astimezone(timezone.utc) - timedelta(days=30)).date().isoformat()
    rows = connection.execute("SELECT * FROM bookings WHERE date >= ? AND status IN ('pending','active','checked_in') AND "
                              "(organizer_id = ? OR id IN (SELECT booking_id FROM booking_attendees WHERE user_id = ?)) ORDER BY date, start_min",
                              (since, actor.id, actor.id)).fetchall()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return _calendar([_event(booking_json(connection, r, actor, settings), stamp) for r in rows], f'{actor.display_name} – room bookings')
