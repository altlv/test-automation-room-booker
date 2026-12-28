"""ROOM-10 (active from/to), ROOM-11 (available for booking), BR-26 (a waitlist only for what you could book), and what
happens down the chain when a room or a person goes. Expected values come from REQUIREMENTS.md."""
import pytest

from .conftest import MONDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox, set_clock

THURSDAY = '2027-01-07'
ROOM = '/rooms/R-BOREAL'
SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def book(user, **values):
    return ok(user.post('/bookings', json=booking(**values)))


def status(user, held):
    return ok(user.get(f"/bookings/{held['id']}"))['status']


def entries(user):
    return [(e['contactName'], e['status']) for e in ok(user.get('/waitlist'))['entries']]


# ---------- ROOM-10: active from and to ----------
@pytest.mark.parametrize('date, bookable', [(MONDAY, False), (TUESDAY, True), (WEDNESDAY, True), (THURSDAY, False)])
def test_room10_the_first_and_last_day_count_and_the_days_beside_them_do_not(ada, fran, date, bookable):
    ok(fran.patch(ROOM, json={'activeFrom': TUESDAY, 'activeTo': WEDNESDAY}))
    answer = ada.post('/bookings', json=booking(date=date))
    if bookable:
        assert ok(answer)['date'] == date
    else:
        error = assert_error(answer, 422, 'ROOM_OUTSIDE_DATES')
        assert error['message'] == 'Boreal can only be booked from 05/01/2027 to 06/01/2027'


@pytest.mark.parametrize('dates, refused, message', [
    ({'activeFrom': WEDNESDAY}, TUESDAY, 'Boreal can only be booked from 06/01/2027'),
    ({'activeTo': TUESDAY}, WEDNESDAY, 'Boreal can only be booked to 05/01/2027')])
def test_room10_one_empty_date_means_no_limit_on_that_side(ada, fran, dates, refused, message):
    ok(fran.patch(ROOM, json=dates))
    assert assert_error(ada.post('/bookings', json=booking(date=refused)), 422, 'ROOM_OUTSIDE_DATES')['message'] == message
    assert book(ada, date=WEDNESDAY if refused == TUESDAY else TUESDAY)['status'] == 'active'
    ok(fran.patch(ROOM, json={'activeFrom': None, 'activeTo': None}))
    assert book(ada, date=refused, requestKey='K2')['status'] == 'active'


@pytest.mark.parametrize('body', [{'activeFrom': WEDNESDAY, 'activeTo': TUESDAY}, {'activeFrom': '06/01/2027'}, {'activeTo': '2027-02-30'},
                                  {'activeFrom': 5}, {'activeTo': ''}, {'bookable': 'yes'}, {'bookable': None}, {'bookable': 1}])
def test_room10_room11_a_bad_value_changes_nothing(fran, body):
    before = ok(fran.get(ROOM))
    assert_error(fran.patch(ROOM, json=body), 400, 'VALIDATION_ERROR')
    assert ok(fran.get(ROOM)) == before


def test_room10_a_new_end_date_before_the_stored_start_date_is_refused(fran):
    ok(fran.patch(ROOM, json={'activeFrom': WEDNESDAY}))
    assert_error(fran.patch(ROOM, json={'activeTo': TUESDAY}), 400, 'VALIDATION_ERROR')


def test_room10_a_room_can_be_created_with_dates_and_switched_off(ada, fran):
    made = ok(fran.post('/rooms', json={'id': 'R-NEW', 'buildingId': 'B-HQ', 'name': 'New', 'floor': 1, 'capacity': 4,
                                        'activeFrom': TUESDAY, 'activeTo': WEDNESDAY, 'bookable': False}))
    assert (made['activeFrom'], made['activeTo'], made['bookable']) == (TUESDAY, WEDNESDAY, False)
    seen = ok(ada.get('/rooms/R-NEW'))          # everyone can read why it cannot be booked
    assert (seen['activeFrom'], seen['activeTo'], seen['bookable']) == (TUESDAY, WEDNESDAY, False)


def test_room10_shorter_dates_first_name_the_bookings_they_would_cancel(client, ada, bo, fran):
    inside, outside = book(ada, date=TUESDAY), book(bo, date=THURSDAY, requestKey='K2')
    refused = assert_error(fran.patch(ROOM, json={'activeTo': WEDNESDAY}), 409, 'BOOKINGS_OUTSIDE_DATES')
    assert refused['details'] == [{'bookingId': outside['id'], 'date': THURSDAY, 'start': '10:00', 'end': '11:00'}]
    assert ok(fran.get(ROOM))['activeTo'] is None and status(fran, outside) == 'active'          # nothing happened yet

    ok(fran.patch(ROOM, params={'cancelOutside': 'true'}, json={'activeTo': WEDNESDAY}))
    assert (status(fran, inside), status(fran, outside)) == ('active', 'cancelled')
    assert ok(fran.get(f"/bookings/{outside['id']}"))['cancelReason'] == 'ROOM_DATES_CHANGED'
    [told] = outbox(client, type='BOOKING_CANCELLED')
    assert told['recipientId'] == 'U-BO' and 'Boreal can only be booked to 06/01/2027' in told['body']
    [entry] = [e for e in ok(fran.get('/audit', params={'entity': 'room'}))['entries'] if e['action'] == 'ROOM_UPDATED']
    assert (entry['before']['activeTo'], entry['after']['activeTo'], entry['after']['cancelledBookings']) == (None, WEDNESDAY, [outside['id']])


def test_room10_confirming_fewer_seats_does_not_also_cancel_bookings_outside_the_dates(ada, fran):
    late = book(ada, date=THURSDAY, attendeeCount=6)
    assert_error(fran.patch(ROOM, params={'confirm': 'true'}, json={'capacity': 4, 'activeTo': WEDNESDAY}), 409, 'BOOKINGS_OUTSIDE_DATES')
    assert status(fran, late) == 'active' and ok(fran.get(ROOM))['capacity'] == 8


def test_room10_a_meeting_under_way_is_not_touched(client, ada, fran):
    running = book(ada, date=MONDAY)
    set_clock(client, '2027-01-04T10:05')
    ok(fran.patch(ROOM, json={'activeFrom': TUESDAY}))
    assert status(fran, running) == 'active'


def test_room10_reports_count_no_open_hours_outside_the_dates(fran):
    ok(fran.patch(ROOM, json={'activeFrom': TUESDAY, 'activeTo': WEDNESDAY}))
    rows = ok(fran.get('/reports/utilization', params={'from': MONDAY, 'to': THURSDAY, 'buildingId': 'B-HQ'}))['rows']
    hours = {r['roomId']: r['openMinutes'] / 60 for r in rows}
    assert (hours['R-BOREAL'], hours['R-ATLAS']) == (29.0, 58.0)          # 2 and 4 days of 14 h 30


# ---------- ROOM-11: available for booking ----------
def test_room11_switched_off_keeps_the_bookings_but_takes_no_new_ones(ada, bo, fran):
    held = book(ada)
    ok(fran.patch(ROOM, json={'bookable': False}))
    assert status(ada, held) == 'active'
    assert assert_error(bo.post('/bookings', json=booking(date=WEDNESDAY, requestKey='K2')), 422, 'ROOM_NOT_BOOKABLE')['message'] \
        == 'Boreal is not available for booking at the moment'
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'title': 'Renamed', 'attendeeCount': 5}))['title'] == 'Renamed'
    assert_error(ada.patch(f"/bookings/{held['id']}", json={'end': '12:00'}), 422, 'ROOM_NOT_BOOKABLE')
    assert ok(ada.post(f"/bookings/{held['id']}/cancel"))['status'] == 'cancelled'
    ok(fran.patch(ROOM, json={'bookable': True}))
    assert book(bo, date=WEDNESDAY, requestKey='K3')['status'] == 'active'


def test_room11_an_open_offer_is_withdrawn_and_comes_back_with_the_room(client, ada, bo, cy, fran):
    held = book(cy)
    first, second = ok(ada.post('/waitlist', json=SLOT)), ok(bo.post('/waitlist', json=SLOT))
    ok(cy.post(f"/bookings/{held['id']}/cancel"))
    assert entries(fran) == [('Ada Lindqvist', 'offered'), ('Bo Marsh', 'waiting')]
    ok(fran.patch(ROOM, json={'bookable': False}))
    assert entries(fran) == [('Ada Lindqvist', 'waiting'), ('Bo Marsh', 'waiting')]
    [told] = outbox(client, type='WAITLIST_CHANGED')
    assert told['recipientId'] == 'U-ADA' and 'You keep your place in line' in told['body']
    ok(fran.patch(ROOM, json={'bookable': True}))
    assert entries(fran) == [('Ada Lindqvist', 'offered'), ('Bo Marsh', 'waiting')]
    assert first['position'] < second['position']


# ---------- down the chain ----------
def test_room05_closing_a_room_closes_its_waitlist_and_tells_everyone_waiting(client, ada, bo, cy, fran):
    book(cy)
    ok(ada.post('/waitlist', json=SLOT))
    ok(bo.post('/waitlist', json=SLOT))
    ok(fran.post(f'{ROOM}/deactivate'))
    assert entries(fran) == [('Ada Lindqvist', 'left'), ('Bo Marsh', 'left')]
    told = outbox(client, type='WAITLIST_CHANGED')
    assert {n['recipientId'] for n in told} == {'U-ADA', 'U-BO'}
    assert all('Boreal was taken out of service' in n['body'] for n in told)
    assert outbox(client, type='WAITLIST_OFFER') == []
    actions = [e['action'] for e in ok(fran.get('/audit', params={'entity': 'waitlist'}))['entries']]
    assert actions.count('WAITLIST_CLOSED') == 2


def test_room10_new_dates_close_only_the_waitlist_entries_outside_them(ada, bo, cy, fran):
    book(cy)
    book(cy, date=THURSDAY, requestKey='K2')
    ok(ada.post('/waitlist', json=SLOT))
    ok(bo.post('/waitlist', json=SLOT | {'date': THURSDAY}))
    ok(fran.patch(ROOM, params={'cancelOutside': 'true'}, json={'activeTo': WEDNESDAY}))
    assert entries(fran) == [('Ada Lindqvist', 'waiting'), ('Bo Marsh', 'left')]


@pytest.mark.parametrize('freed_first', [True, False])
def test_auth06_a_deactivated_person_leaves_the_waitlist_and_the_next_in_line_gets_the_offer(client, ada, bo, cy, fran, freed_first):
    held = book(cy)
    ok(bo.post('/waitlist', json=SLOT))
    ok(ada.post('/waitlist', json=SLOT))

    def free():
        ok(cy.post(f"/bookings/{held['id']}/cancel"))

    def deactivate():
        ok(fran.patch('/users/U-BO', json={'active': False}))
    for step in (free, deactivate) if freed_first else (deactivate, free):
        step()
    assert entries(fran) == [('Bo Marsh', 'left'), ('Ada Lindqvist', 'offered')]
    assert len(outbox(client, recipient='U-ADA', type='WAITLIST_OFFER')) == 1


# ---------- BR-26: a waitlist only for what you could book ----------
AURORA = {'roomId': 'R-AURORA', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def test_br26_nobody_waits_for_a_room_they_may_not_book(ada, cy, fran):
    book(fran, roomId='R-AURORA')
    assert_error(ada.post('/waitlist', json=AURORA), 403, 'ROOM_RESTRICTED')
    assert_error(fran.post('/waitlist', json=AURORA | {'userId': 'U-ADA'}), 403, 'ROOM_RESTRICTED')          # Ada could not claim it
    assert entries(fran) == []
    assert ok(cy.post('/waitlist', json=AURORA | {'userId': 'U-ADA'}))['userId'] == 'U-ADA'                   # Cy books for Ada, and may use this room


def test_br26_nobody_waits_longer_than_the_room_can_be_booked(ada, fran):
    book(fran, roomId='R-KILN', start='10:00', end='11:00', attendeeCount=2)
    error = assert_error(ada.post('/waitlist', json={'roomId': 'R-KILN', 'date': TUESDAY, 'start': '10:00', 'end': '13:00'}), 422, 'SLOT_NOT_BOOKABLE')
    assert error['details'] == [{'reason': 'DURATION_TOO_LONG'}]


def test_br26_nobody_waits_for_what_they_already_have(ada, bo):
    mine = book(ada)
    assert assert_error(ada.post('/waitlist', json=SLOT), 409, 'ALREADY_YOURS')['details'] == [{'bookingId': mine['id']}]
    assert ok(bo.post('/waitlist', json=SLOT))['status'] == 'waiting'


def test_br26_someone_at_their_booking_limit_is_told_a_free_slot_is_free(ada):
    book(ada, start='07:00', end='21:30', roomId='R-CEDAR')          # a whole day: their daily limit (BR-15)
    assert_error(ada.post('/waitlist', json=SLOT), 409, 'SLOT_AVAILABLE')


def test_room05_closing_a_room_leaves_waits_for_times_already_gone_as_they_were(client, ada, cy, fran):
    book(cy, date=MONDAY)
    ok(ada.post('/waitlist', json=SLOT | {'date': MONDAY}))
    set_clock(client, '2027-01-04T10:30')
    ok(fran.post(f'{ROOM}/deactivate'))
    assert entries(fran) == [('Ada Lindqvist', 'waiting')]
    assert outbox(client, type='WAITLIST_CHANGED') == []
