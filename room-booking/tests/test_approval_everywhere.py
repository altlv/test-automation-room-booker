"""BR-18 and ROOM-11 on every way to a booking: a series, a waitlist claim, a later change. Found missing by the third review
(VETTING.md): each rule was only tested for a single new booking. Expected values come from REQUIREMENTS.md."""
import pytest

from .conftest import TUESDAY, WEDNESDAY, assert_error, booking, outbox, run_job, set_clock

AURORA = {'roomId': 'R-AURORA', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}
SERIES = {'title': 'Board', 'attendeeCount': 4, 'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'requestKey': 'S',
          'recurrence': {'frequency': 'daily', 'count': 3}}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def mine(user):
    found = ok(user.get('/bookings', params={'mine': 'true', 'from': TUESDAY, 'to': '2027-01-31', 'status': 'pending,active,cancelled,rejected'}))
    return [(b['date'], b['start'], b['status']) for b in found['bookings']]


@pytest.mark.parametrize('where', [{'roomId': 'R-AURORA'}, {'roomId': 'R-EMBER', 'attendeeCount': 13}], ids=['approval-room', 'more-than-12-people'])
def test_br18_every_date_of_a_series_waits_for_approval(ada, where):
    ok(ada.post('/series', json=SERIES | where))
    assert mine(ada) == [(TUESDAY, '10:00', 'pending'), (WEDNESDAY, '10:00', 'pending'), ('2027-01-07', '10:00', 'pending')]


def test_br18_moving_an_approved_series_needs_new_approval(ada, fran):
    made = ok(ada.post('/series', json=SERIES | {'roomId': 'R-AURORA'}))
    for b in made['bookings']:
        ok(fran.post(f"/bookings/{b['id']}/approve"))
    ok(ada.patch(f"/series/{made['series']['id']}", json={'title': 'Board, renamed'}))
    assert {s for _, _, s in mine(ada)} == {'active'}
    ok(ada.patch(f"/series/{made['series']['id']}", json={'start': '13:00', 'end': '14:00'}))
    assert {(start, s) for _, start, s in mine(ada)} == {('13:00', 'pending')}


def test_room11_rec03_a_series_moved_to_another_room_can_still_change_its_time(ada, fran):
    made = ok(ada.post('/series', json=SERIES | {'roomId': 'R-CEDAR'}))
    ok(fran.patch('/rooms/R-CEDAR', json={'bookable': False}))
    ok(ada.patch(f"/series/{made['series']['id']}", json={'start': '13:00', 'end': '14:00'}))
    held = ok(ada.get('/bookings', params={'mine': 'true'}))['bookings']
    assert {(b['roomId'], b['start'], b['status']) for b in held} == {('R-EMBER', '13:00', 'active')}


def offered(client, ada, bo):
    """Bo holds the boardroom, Ada waits, Bo cancels: Ada has an offer."""
    held = ok(bo.post('/bookings', json=booking(**AURORA)))
    entry = ok(ada.post('/waitlist', json=AURORA))
    ok(bo.post(f"/bookings/{held['id']}/cancel"))
    assert len(outbox(client, recipient='U-ADA', type='WAITLIST_OFFER')) == 1
    return entry


def test_br18_br22_claiming_an_offer_for_an_approval_room_waits_for_approval(client, ada, bo):
    entry = offered(client, ada, bo)
    claimed = ok(ada.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Board', 'attendeeCount': 4, 'requestKey': 'c'}))
    assert claimed['status'] == 'pending'
    assert mine(ada) == [(TUESDAY, '10:00', 'pending')]


@pytest.mark.parametrize('how', ['by-hand', 'not-decided-in-time'])
def test_br18_br22_a_rejected_request_offers_the_room_to_the_next_in_line(client, ada, bo, fran, how):
    held = ok(bo.post('/bookings', json=booking(**AURORA)))
    # Somebody waiting for the second half hour can still use it when the request lapses at its start.
    ok(ada.post('/waitlist', json=AURORA if how == 'by-hand' else AURORA | {'start': '10:30'}))
    if how == 'by-hand':
        ok(fran.post(f"/bookings/{held['id']}/reject", json={'reason': 'Audit'}))
    else:
        set_clock(client, f'{TUESDAY}T09:00')                # 10:00 in Aurora's building
        run_job(client, 'reject-stale-pending')
    assert ok(bo.get(f"/bookings/{held['id']}"))['status'] == 'rejected'
    assert len(outbox(client, recipient='U-ADA', type='WAITLIST_OFFER')) == 1


def test_br26_room11_nobody_waits_for_a_taken_slot_in_a_room_switched_off(ada, bo, fran):
    ok(bo.post('/bookings', json=booking()))
    ok(fran.patch('/rooms/R-BOREAL', json={'bookable': False}))
    error = assert_error(ada.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}), 422, 'SLOT_NOT_BOOKABLE')
    assert error['details'] == [{'reason': 'ROOM_NOT_BOOKABLE'}]
    assert ok(fran.get('/waitlist'))['entries'] == []


@pytest.mark.parametrize('person', ['ada', 'bo', 'cy', 'fran'])
def test_room07_search_says_a_free_approval_room_is_available_to_everyone_who_books(as_user, person):
    rooms = ok(as_user(person).get('/rooms', params={'date': TUESDAY, 'start': '10:00', 'end': '11:00'}))['rooms']
    [aurora] = [r for r in rooms if r['id'] == 'R-AURORA']
    assert (aurora['available'], aurora['unavailableReason']) == (True, None)
