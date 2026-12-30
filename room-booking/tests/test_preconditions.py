"""What has to be true before a booking can happen, tried on every way of getting one (FEATURE-MAP.md).

A rule is easy to add in one place and forget in another: the waitlist once offered rooms that were out of service, while
booking them was refused correctly. So this is a grid. The rows are every reason a slot cannot be booked, the columns
every way a person can come by a slot. A new reason in rooms.REASONS without a row here fails the first test."""
import pytest

from booking.rooms import REASONS

from .conftest import MONDAY, SATURDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox

ROOM = 'R-BOREAL'
SLOT = {'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def patch_room(**changes):
    return lambda fran: ok(fran.patch(f'/rooms/{ROOM}', params={'cancelOutside': 'true'}, json=changes))


# reason: (what makes it so, the slot, the code that refuses a booking)
BLOCKED = {
    'inactive': (lambda fran: ok(fran.post(f'/rooms/{ROOM}/deactivate')), SLOT, 'ROOM_INACTIVE'),
    'outside-dates: not open yet': (patch_room(activeFrom=WEDNESDAY), SLOT, 'ROOM_OUTSIDE_DATES'),
    'outside-dates: no longer open': (patch_room(activeTo=MONDAY), SLOT, 'ROOM_OUTSIDE_DATES'),
    'not-bookable': (patch_room(bookable=False), SLOT, 'ROOM_NOT_BOOKABLE'),
    'closed-day': (lambda fran: None, SLOT | {'date': SATURDAY}, 'WEEKEND_NOT_BOOKABLE'),
    'outside-opening-hours': (lambda fran: None, SLOT | {'start': '06:00', 'end': '07:00'}, 'OUTSIDE_OPENING_HOURS'),
    'closure': (lambda fran: ok(fran.post('/buildings/B-HQ/closures', params={'confirm': 'true'}, json={'name': 'Fire drill', **SLOT})), SLOT, 'BUILDING_CLOSED'),
    'past': (lambda fran: None, {'date': MONDAY, 'start': '07:00', 'end': '08:00'}, 'BOOKING_IN_PAST'),
    'too-long': (patch_room(policies={'maxDurationMinutes': 30}), SLOT, 'DURATION_TOO_LONG'),
    'maintenance': (lambda fran: ok(fran.post(f'/rooms/{ROOM}/maintenance', params={'cancelOverlapping': 'true'}, json={'reason': 'Paint', **SLOT})), SLOT, 'BOOKING_CONFLICT'),
    'booked': (lambda fran: ok(fran.post('/bookings', json=booking(**SLOT, requestKey='taken'))), SLOT, 'BOOKING_CONFLICT'),
}
CASES = [pytest.param(name.split(':')[0], *row, id=name) for name, row in BLOCKED.items()]
# The reasons an admin or a colleague can bring about while somebody already waits for the slot.
SUDDEN = [c for c in CASES if c.values[0] in ('inactive', 'outside-dates', 'not-bookable', 'closure', 'maintenance')]
grid = pytest.mark.parametrize('reason, block, slot, code', CASES)
sudden = pytest.mark.parametrize('reason, block, slot, code', SUDDEN)


def mine(user):
    return ok(user.get('/bookings', params={'mine': 'true'}))['bookings']


def test_srch02_every_reason_a_slot_cannot_be_booked_is_in_this_grid():
    assert {c.values[0] for c in CASES} == set(REASONS)


@grid
def test_br01_the_slot_cannot_be_booked(ada, fran, reason, block, slot, code):
    block(fran)
    assert_error(ada.post('/bookings', json=booking(**slot)), 409 if code == 'BOOKING_CONFLICT' else 422, code)
    assert mine(ada) == []


@grid
def test_br01_facility_admins_are_held_to_it_too(fran, reason, block, slot, code):
    block(fran)
    before = mine(fran)
    assert_error(fran.post('/bookings', json=booking(**slot)), 409 if code == 'BOOKING_CONFLICT' else 422, code)
    assert mine(fran) == before


@grid
def test_br13_a_booking_cannot_be_moved_there(ada, fran, reason, block, slot, code):
    elsewhere = SLOT | {'date': WEDNESDAY if code != 'ROOM_OUTSIDE_DATES' else slot['date']}
    if reason == 'inactive' or code == 'ROOM_OUTSIDE_DATES':
        elsewhere = {'date': MONDAY, 'start': '14:00', 'end': '15:00'}
    held = ok(ada.post('/bookings', json=booking(**elsewhere)))
    block(fran)
    status = ok(ada.get(f"/bookings/{held['id']}"))['status']
    if status == 'cancelled':          # closing the room for good, or for that date, cancelled it: nothing left to move
        assert reason in ('inactive', 'outside-dates')
        return
    assert_error(ada.patch(f"/bookings/{held['id']}", json=slot), 409 if code == 'BOOKING_CONFLICT' else 422, code)
    now = ok(ada.get(f"/bookings/{held['id']}"))
    assert {k: now[k] for k in elsewhere} == elsewhere


# Not closed-day: a daily series means Monday to Friday (REC-01), so it has no weekend date to skip.
@pytest.mark.parametrize('reason, block, slot, code', [c for c in CASES if c.id != 'closed-day'])
def test_rec02_a_series_skips_it_and_says_why(ada, fran, reason, block, slot, code):
    block(fran)
    series = booking(**slot) | {'recurrence': {'frequency': 'daily', 'count': 1}, 'mode': 'skip_conflicts'}
    error = assert_error(ada.post('/series', json=series), 409, 'SERIES_CONFLICT')
    assert [s['code'] for s in error['details']] == [code]
    assert mine(ada) == []


@grid
def test_room03_search_shows_the_room_as_unavailable_with_the_reason(ada, fran, reason, block, slot, code):
    block(fran)
    shown = {r['id']: r for r in ok(ada.get('/rooms', params=slot | {'buildingId': 'B-HQ'}))['rooms']}
    if reason == 'inactive':
        assert ROOM not in shown          # ROOM-05: not offered at all
    else:
        assert (shown[ROOM]['available'], shown[ROOM]['unavailableReason']) == (False, reason)
    assert ROOM not in {r['id'] for r in ok(ada.get('/rooms', params=slot | {'onlyAvailable': 'true'}))['rooms']}


@grid
def test_srch07_find_a_time_never_proposes_it(ada, fran, reason, block, slot, code):
    block(fran)
    found = ok(ada.get('/find-time', params={'from': slot['date'], 'to': slot['date'], 'duration': 60, 'roomIds': ROOM}))['slots']
    assert not [s for s in found if s['start'] < slot['end'] and s['end'] > slot['start']]


# Not past: the day view shows the whole day; booking an earlier hour is refused (first test). Not too long: a shorter one fits.
@pytest.mark.parametrize('reason, block, slot, code', [c for c in CASES if c.id not in ('past', 'too-long')])
def test_cal01_the_day_view_does_not_show_it_as_free(fran, reason, block, slot, code):
    block(fran)
    free = ok(fran.get(f'/rooms/{ROOM}/schedule', params={'date': slot['date']}))['free']
    assert not [f for f in free if f['start'] < slot['end'] and f['end'] > slot['start']]


@grid
def test_br26_there_is_a_waitlist_only_when_the_slot_is_taken_by_a_booking(ada, fran, reason, block, slot, code):
    block(fran)
    answer = ada.post('/waitlist', json=slot | {'roomId': ROOM})
    if reason == 'booked':
        assert ok(answer)['status'] == 'waiting'
    else:
        assert_error(answer, *((404, 'ROOM_NOT_FOUND') if reason == 'inactive' else (422, 'SLOT_NOT_BOOKABLE')))
        assert ok(ada.get('/me/waitlist'))['entries'] == []


@sudden
def test_br26_the_waitlist_never_offers_a_slot_that_cannot_be_booked(client, ada, bo, fran, reason, block, slot, code):
    ok(bo.post('/bookings', json=booking(**slot)))
    ok(ada.post('/waitlist', json=slot | {'roomId': ROOM}))
    block(fran)
    [held] = mine(bo)
    if held['status'] != 'cancelled':          # the switch keeps bookings; free the slot by hand
        ok(bo.post(f"/bookings/{held['id']}/cancel"))
    assert outbox(client, recipient='U-ADA', type='WAITLIST_OFFER') == []
    [entry] = ok(ada.get('/me/waitlist'))['entries']
    assert entry['status'] == ('left' if reason in ('inactive', 'outside-dates') else 'waiting')


@sudden
def test_br26_an_open_offer_does_not_outlive_the_room(client, ada, bo, fran, reason, block, slot, code):
    held = ok(bo.post('/bookings', json=booking(**slot)))
    entry = ok(ada.post('/waitlist', json=slot | {'roomId': ROOM}))
    ok(bo.post(f"/bookings/{held['id']}/cancel"))
    assert len(outbox(client, recipient='U-ADA', type='WAITLIST_OFFER')) == 1
    block(fran)
    claim = ada.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Mine', 'attendeeCount': 2, 'requestKey': 'claim'})
    assert claim.status_code in (409, 422) and mine(ada) == []
