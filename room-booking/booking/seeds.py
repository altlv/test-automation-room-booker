"""Fixture data: the base (buildings, rooms, users, holidays, workshop sessions) and seed profiles (TEST-02).

Profiles insert bookings directly, relative to the application clock, so they work with a frozen APP_NOW too."""
from datetime import timedelta
import json
import random

from .db import load_seed, new_id
from .timeutil import iso_utc, parse_time

HQ_TZ = 'Europe/Berlin'


def load_base(connection, settings):
    seed = load_seed()
    now = iso_utc(settings.clock.now())
    for b in seed['buildings']:
        connection.execute('INSERT INTO buildings VALUES (?,?,?,?,?)', (b['id'], b['name'], b['address'], b['timeZone'], json.dumps(b['openingHours'])))
    connection.executemany('INSERT INTO floors VALUES (:buildingId, :id, :name, 1)', seed['floors'])
    for r in seed['rooms']:
        p = r.get('policies', {})
        connection.execute('INSERT INTO rooms VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?)',
                           (r['id'], r['buildingId'], r['name'], r['floor'], r['capacity'], json.dumps(r['equipment']), json.dumps(r['accessibility']),
                            p.get('maxDurationMinutes'), int(p.get('requiresApproval', False)),
                            json.dumps(p['allowedRoles']) if p.get('allowedRoles') else None, p.get('bufferMinutes', 0), int(p.get('checkInRequired', True)),
                            r.get('sizeM2'), r.get('notes', ''), r.get('activeFrom'), r.get('activeTo'), int(r.get('bookable', True))))
    for u in seed['users']:
        connection.execute('INSERT INTO users (id, username, display_name, role, password_hash, created_at) VALUES (?,?,?,?,?,?)',
                           (u['id'], u['username'], u['displayName'], u['role'], u['passwordHash'], now))
    for d in seed['delegations']:
        connection.execute('INSERT INTO delegations VALUES (?, ?)', (d['principalId'], d['assistantId']))
    buildings = [b['id'] for b in seed['buildings']]
    this_year = settings.clock.local(HQ_TZ).year
    for year, h in ((y, h) for y in (this_year, this_year + 1) for h in seed['holidays']):      # CLOS-04
        for building_id in (buildings if h['buildingId'] == '*' else [h['buildingId']]):
            connection.execute('INSERT INTO closures VALUES (?,?,?,?,NULL,NULL,?,?)',
                               (new_id(connection, 'CL', settings), building_id, h['name'], f"{year}-{h['monthDay']}", 'system', now))
    connection.executemany('INSERT INTO sessions VALUES (:id,:title,:capacity)', seed['sessions'])


def insert_booking(connection, settings, room_id, organizer_id, title, count, day, start, end, key, status='active', attendees=(), private=False):
    now = iso_utc(settings.clock.now())
    booking_id = new_id(connection, 'BK', settings)
    connection.execute(
        'INSERT INTO bookings (id, room_id, organizer_id, created_by, title, private, attendee_count, date, start_min, end_min, request_key, '
        'fingerprint, status, created_at, updated_at, checked_in_at, cancelled_at, cancel_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (booking_id, room_id, organizer_id, organizer_id, title, int(private), count, day.isoformat(), parse_time(start, 'start'),
         parse_time(end, 'end'), key, 'seed', status, now, now, now if status == 'checked_in' else None,
         now if status == 'cancelled' else None, 'USER_CANCELLED' if status == 'cancelled' else None))
    connection.executemany('INSERT INTO booking_attendees VALUES (?, ?)', [(booking_id, a) for a in attendees])
    return booking_id


def next_weekday(settings, offset=1):
    day = settings.clock.local(HQ_TZ).date() + timedelta(days=offset)
    while day.weekday() >= 5 or _holiday(day):
        day += timedelta(days=1)
    return day


def _holiday(day):
    return any(h['monthDay'] == f'{day:%m-%d}' for h in load_seed()['holidays'])


def empty(connection, settings):
    pass


def demo(connection, settings):
    day = next_weekday(settings)
    samples = [
        ('R-CEDAR', 'U-FRAN', 'Sprint review', 9, '09:00', '10:30', ['U-ADA', 'U-BO'], False),
        ('R-CEDAR', 'U-BO', 'Test strategy sync', 6, '11:00', '12:00', ['U-ADA'], False),
        ('R-ATLAS', 'U-ADA', 'Pairing: flaky suite', 2, '09:30', '11:30', ['U-BO'], False),
        ('R-EMBER', 'U-FRAN', 'All-hands rehearsal', 12, '14:00', '16:00', [], False),
        ('R-DUNE', 'U-BO', 'Vendor call', 1, '13:00', '13:30', [], False),
        ('R-BOREAL', 'U-ADA', '1:1 with manager', 2, '15:00', '15:30', [], True),
        ('R-FJORD', 'U-CY', 'North team planning', 5, '10:00', '11:00', [], False),
        ('R-MILL', 'U-BO', 'Lab walkthrough', 7, '13:00', '14:30', [], False),
    ]
    for n, (room, organizer, title, count, start, end, attendees, private) in enumerate(samples, 1):
        insert_booking(connection, settings, room, organizer, title, count, day, start, end, f'demo-{n}', attendees=attendees, private=private)
    insert_booking(connection, settings, 'R-AURORA', 'U-CY', 'Board preparation', 14, day + timedelta(days=1) if (day + timedelta(days=1)).weekday() < 5
                   else next_weekday(settings, 3), '10:00', '12:00', 'demo-pending', status='pending', attendees=['U-ADA'])
    insert_support(connection, settings, 'SR-DEMO1', 'U-BO', 'ROOM', 'Ember projector shows no picture',
                   'The ceiling projector in Ember stays on "no signal" with both HDMI cables.', room_id='R-EMBER')
    insert_support(connection, settings, 'SR-DEMO2', 'U-ADA', 'ACCOUNT', 'Can Cy book for me?',
                   'I would like Cy Okafor to be able to book rooms for me while I travel.',
                   reply=('U-FRAN', 'Done: Cy is now your delegate. You can change this in Settings any time.'))


def insert_support(connection, settings, request_id, requester, topic, subject, message, room_id=None, reply=None):
    """Demo support requests (SUP): one open, one answered. Fixed IDs, so tours and screenshots can point at them."""
    now = iso_utc(settings.clock.now())
    connection.execute('INSERT INTO support_requests (id, requester_id, topic, subject, status, booking_id, room_id, request_key, '
                       'fingerprint, created_at, updated_at) VALUES (?,?,?,?,?,NULL,?,?,?,?,?)',
                       (request_id, requester, topic, subject, 'answered' if reply else 'open', room_id, f'demo-{request_id}',
                        'seed', now, now))
    connection.execute('INSERT INTO support_messages (id, request_id, author_id, from_admin, body, created_at) VALUES (?,?,?,0,?,?)',
                       (f'{request_id}-M1', request_id, requester, message, now))
    if reply:
        connection.execute('INSERT INTO support_messages (id, request_id, author_id, from_admin, body, created_at) VALUES (?,?,?,1,?,?)',
                           (f'{request_id}-M2', request_id, reply[0], reply[1], now))


def busy_week(connection, settings):
    """About 80% of HQ hourly slots booked Monday to Friday next week."""
    rng = random.Random(2027)
    today = settings.clock.local(HQ_TZ).date()
    monday = today + timedelta(days=7 - today.weekday())
    organizers = ['U-ADA', 'U-BO', 'U-CY', 'U-FRAN']
    n = 0
    for offset in range(5):
        day = monday + timedelta(days=offset)
        if _holiday(day):
            continue
        for room, capacity in (('R-ATLAS', 4), ('R-BOREAL', 8), ('R-CEDAR', 12), ('R-DUNE', 2), ('R-EMBER', 12)):
            for hour in range(7, 20):
                if room == 'R-EMBER' and hour % 2:     # leave Ember's 15-minute buffer room
                    continue
                if rng.random() < 0.8:
                    n += 1
                    insert_booking(connection, settings, room, organizers[n % 4], f'Busy-week meeting {n}', rng.randint(1, capacity), day,
                                   f'{hour:02d}:00', f'{hour:02d}:45' if room == 'R-EMBER' else f'{hour + 1:02d}:00', f'busy-{n}')


def edge_cases(connection, settings):
    """Bookings on the boundaries the rules care about."""
    day = next_weekday(settings)
    horizon = settings.clock.local(HQ_TZ).date() + timedelta(days=settings.horizon_days)
    while horizon.weekday() >= 5 or _holiday(horizon):
        horizon -= timedelta(days=1)
    rows = [
        ('R-ATLAS', 'U-ADA', 'First slot of the day', 1, day, '07:00', '07:15', 'active'),
        ('R-ATLAS', 'U-ADA', 'Last slot of the day', 1, day, '21:15', '21:30', 'active'),
        ('R-BOREAL', 'U-BO', 'Four-hour workshop', 8, day, '08:00', '12:00', 'active'),
        ('R-BOREAL', 'U-BO', 'Back-to-back A', 2, day, '12:00', '13:00', 'active'),
        ('R-BOREAL', 'U-ADA', 'Back-to-back B', 2, day, '13:00', '14:00', 'active'),
        ('R-CEDAR', 'U-ADA', 'At full capacity', 12, day, '09:00', '10:00', 'active'),
        ('R-CEDAR', 'U-BO', 'Cancelled earlier', 3, day, '10:00', '11:00', 'cancelled'),
        ('R-EMBER', 'U-FRAN', 'Needs approval (14 people)', 14, day, '10:00', '11:00', 'pending'),
        ('R-EMBER', 'U-FRAN', 'After the cleaning buffer', 4, day, '11:15', '12:00', 'active'),
        ('R-DUNE', 'U-CY', 'On the horizon day', 1, horizon, '09:00', '09:30', 'active'),
        ('R-MILL', 'U-BO', 'Longest allowed (the whole day)', 8, day, '07:00', '21:30', 'active'),
    ]
    for n, (room, organizer, title, count, d, start, end, status) in enumerate(rows, 1):
        insert_booking(connection, settings, room, organizer, title, count, d, start, end, f'edge-{n}', status=status)


PROFILES = {'empty': empty, 'demo': demo, 'busy-week': busy_week, 'edge-cases': edge_cases}
