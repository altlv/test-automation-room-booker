"""A room that goes off limits, at once or from a date and time (the owner's rule of 2 January 2027). Confirmed bookings move to
the best free room first; then the requests nobody approved are cancelled, and the message names what is still free.
ROOM-05, ROOM-10, ROOM-11. Expected values come from REQUIREMENTS.md."""
import pytest

from .conftest import MONDAY, TUESDAY, WEDNESDAY, assert_error, outbox, set_clock
from .test_switched_off_rooms import CEDAR, book, ok

NOON = f'{TUESDAY}T12:00'
WAYS = {          # the three ways a room goes: switched off, out of service, outside its dates
    'switched off': lambda fran: ok(fran.patch(CEDAR, json={'bookable': False})),
    'out of service': lambda fran: ok(fran.post(f'{CEDAR}/deactivate')),
    'outside its dates': lambda fran: ok(fran.patch(CEDAR, params={'cancelOutside': 'true'}, json={'activeTo': MONDAY})),
}
every_way = pytest.mark.parametrize('way', WAYS)


def one(user, held):
    return ok(user.get(f"/bookings/{held['id']}"))


def where(user, held):
    now = one(user, held)
    return now['roomId'], now['status']


def told(client, who, kind):
    return [n['body'] for n in outbox(client, recipient=who, type=kind)]


def off(fran, moment=None, room=CEDAR):
    return ok(fran.patch(room, json={'bookable': False} | ({'offLimitsFrom': moment} if moment else {})))


# ---------- confirmed bookings move ----------
@every_way
def test_room05_room10_room11_a_confirmed_booking_moves_and_stays_confirmed_at_the_same_time(ada, fran, way):
    held = book(ada, title='Planning')
    answer = WAYS[way](fran)
    assert (answer['movedBookings'], answer['cancelledBookings']) == ([held['id']], [])
    now = one(ada, held)
    assert (now['roomId'], now['status'], now['date'], now['start'], now['end'], now['title']) == ('R-EMBER', 'active', TUESDAY, '10:00', '11:00', 'Planning')
    assert now['version'] == held['version'] + 1          # a page opened before the move cannot overwrite it (BR-19)


def test_room11_everyone_concerned_is_told_where_it_went_and_why(client, cy, fran):
    book(cy, organizerId='U-ADA', attendees=['U-BO'], title='Planning')
    off(fran, NOON.replace('12:00', '09:00'))
    for who in ('ada', 'bo', 'cy'):          # the organizer, who is invited, and the assistant who booked it
        [body] = told(client, who, 'BOOKING_CHANGED')
        assert body.startswith(f'Planning in Cedar on {TUESDAY} 10:00-11:00 was moved to Ember, same time. '
                               'Cedar is not available for booking from 05/01/2027 09:00.')
        assert body.endswith('Changed by Fran Duval.')


@pytest.mark.parametrize('taken, best', [
    ([], 'R-EMBER'),                                      # has all of Cedar's features but the adjustable table
    (['R-EMBER'], 'R-BOREAL'),                            # misses 3 of them; Atlas 5, Dune all 6
    (['R-EMBER', 'R-BOREAL'], 'R-ATLAS'),
    (['R-EMBER', 'R-BOREAL', 'R-ATLAS'], 'R-DUNE')])
def test_room11_the_best_room_misses_the_fewest_features(ada, bo, fran, taken, best):
    held = book(ada)
    for i, room in enumerate(taken):
        book(bo, roomId=room, requestKey=f'T{i}')
    off(fran)
    assert where(ada, held) == (best, 'active')


def test_room11_of_rooms_as_good_the_smallest_is_best_and_too_small_is_never_chosen(ada, fran):
    from_boreal = book(ada, roomId='R-BOREAL')            # Cedar (12 seats) and Ember (20) both miss only the screen
    off(fran, room='/rooms/R-BOREAL')
    assert where(ada, from_boreal) == ('R-CEDAR', 'active')
    large = book(ada, attendeeCount=12, start='14:00', end='15:00', requestKey='K2')
    off(fran)
    assert where(ada, large) == ('R-EMBER', 'active')


def test_room11_two_bookings_of_the_same_time_in_two_closed_rooms_do_not_collide(ada, bo, fran):
    first, second = book(ada), book(bo, roomId='R-BOREAL', requestKey='K2')
    off(fran, room='/rooms/R-BOREAL')                     # Cedar is taken, so Bo goes to Ember
    off(fran)                                             # Ember is taken now, Boreal is off: Atlas is left
    assert (where(bo, second), where(ada, first)) == (('R-EMBER', 'active'), ('R-ATLAS', 'active'))


@every_way
def test_room11_with_no_room_free_it_is_cancelled_and_says_so(client, ada, bo, fran, way):
    held = book(ada, attendeeCount=12)
    book(bo, roomId='R-EMBER', requestKey='K2')
    answer = WAYS[way](fran)
    assert (answer['movedBookings'], answer['cancelledBookings']) == ([], [held['id']])
    assert one(ada, held)['cancelReason'] == ('ROOM_DATES_CHANGED' if way == 'outside its dates' else 'ROOM_DEACTIVATED')
    assert 'No other room in the building that is large enough is free at that time.' in told(client, 'ada', 'BOOKING_CANCELLED')[0]


def test_room11_br18_a_confirmed_booking_is_not_moved_to_where_it_would_need_approval(client, ada, fran):
    held = book(ada, roomId='R-FJORD')                    # the only other room there is Aurora, which needs approval
    off(fran, room='/rooms/R-FJORD')
    assert one(ada, held)['status'] == 'cancelled'
    assert 'Free at that time: Aurora boardroom (16 seats, needs approval).' in told(client, 'ada', 'BOOKING_CANCELLED')[0]


def test_room11_the_organizer_can_choose_another_room_afterwards(ada, fran):
    held = book(ada)
    off(fran)
    assert [r['roomId'] for r in ok(ada.get(f"/bookings/{held['id']}/other-rooms"))['rooms']] == ['R-BOREAL', 'R-ATLAS', 'R-DUNE']
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-ATLAS'}))['roomId'] == 'R-ATLAS'


def test_rec04_room11_every_date_of_a_series_moves_on_its_own(ada, bo, fran):
    made = ok(ada.post('/series', json={'roomId': 'R-CEDAR', 'title': 'Stand-up', 'attendeeCount': 2, 'date': TUESDAY, 'start': '09:00', 'end': '09:15',
                                        'recurrence': {'frequency': 'daily', 'count': 2}, 'requestKey': 'S1'}))
    book(bo, roomId='R-EMBER', date=WEDNESDAY, start='09:00', end='10:00', requestKey='K2')
    off(fran)
    assert [where(ada, b) for b in made['bookings']] == [('R-EMBER', 'active'), ('R-BOREAL', 'active')]


def test_aud01_the_log_names_what_moved_and_who_did_it(ada, fran):
    held = book(ada)
    off(fran, NOON.replace('12:00', '09:00'))
    [room] = ok(fran.get('/audit', params={'action': 'ROOM_UPDATED'}))['entries']
    assert (room['actor'], room['before']['offLimitsFrom'], room['after']['offLimitsFrom']) == ('U-FRAN', None, f'{TUESDAY}T09:00')
    assert (room['after']['movedBookings'], room['after']['cancelledBookings']) == ([held['id']], [])
    [line] = ok(fran.get('/audit', params={'action': 'BOOKING_UPDATED'}))['entries']
    assert (line['actor'], line['entityId'], line['before']['roomId'], line['after']['roomId']) == ('U-FRAN', held['id'], 'R-CEDAR', 'R-EMBER')


UNUSABLE = {          # Ember would be best; each of these rules it out for 10:00-11:00 on Tuesday
    'maintenance': lambda fran: ok(fran.post('/rooms/R-EMBER/maintenance', json={'date': TUESDAY, 'start': '10:30', 'end': '12:00', 'reason': 'Paint'})),
    'its dates': lambda fran: ok(fran.patch('/rooms/R-EMBER', json={'activeFrom': WEDNESDAY})),
    'its longest booking': lambda fran: ok(fran.patch('/rooms/R-EMBER', json={'policies': {'maxDurationMinutes': 45}})),
    'off limits itself by then': lambda fran: off(fran, f'{TUESDAY}T10:30', '/rooms/R-EMBER'),
}


@pytest.mark.parametrize('why', UNUSABLE)
def test_room11_nothing_moves_into_a_room_that_could_not_be_booked_then(ada, fran, why):
    held = book(ada)
    UNUSABLE[why](fran)
    off(fran)
    assert where(ada, held) == ('R-BOREAL', 'active')


def test_room11_br18_an_approved_large_booking_moves_and_stays_approved(ada, fran):
    large = ok(fran.post('/rooms', json={'id': 'R-HALL', 'buildingId': 'B-HQ', 'name': 'Hall', 'floor': 1, 'capacity': 30}))
    held = book(ada, roomId='R-EMBER', attendeeCount=14)
    ok(fran.post(f"/bookings/{held['id']}/approve"))
    off(fran, room='/rooms/R-EMBER')
    assert where(ada, held) == (large['id'], 'active')


def test_room11_br15_a_whole_day_moves_although_it_is_all_the_organizer_may_book(ada, fran):
    held = book(ada, start='07:00', end='21:30')
    off(fran)
    assert where(ada, held) == ('R-EMBER', 'active')


def test_room11_best_is_measured_by_what_the_room_had_when_it_was_booked(client, ada, fran):
    held = book(ada)          # emptied, renamed and switched off in one save
    ok(fran.patch(CEDAR, json={'bookable': False, 'equipment': [], 'accessibility': [], 'name': 'Building site'}))
    assert where(ada, held) == ('R-EMBER', 'active')
    [body] = told(client, 'ada', 'BOOKING_CHANGED')
    assert body.startswith('Planning in Cedar') and 'Cedar is not available' in body          # the name she knows


def test_chk02_room11_who_must_check_in_from_now_on_is_told(client, ada, fran):
    held = book(ada, roomId='R-DUNE')                     # a phone booth: no check-in
    book(ada, requestKey='K2', start='14:00', end='15:00')
    off(fran, room='/rooms/R-DUNE')
    assert one(ada, held)['checkInRequired'] is True
    off(fran)
    dune, cedar = sorted(told(client, 'ada', 'BOOKING_CHANGED'), key=lambda b: 'in Dune' not in b)
    assert 'You have to check in there.' in dune and 'check in' not in cedar


@every_way
def test_notif01_a_cancellation_says_who_did_it_and_shows_no_code(client, ada, bo, fran, way):
    book(ada, attendeeCount=12)
    book(bo, roomId='R-EMBER', requestKey='K2')
    WAYS[way](fran)
    [body] = told(client, 'ada', 'BOOKING_CANCELLED')
    assert body.endswith('Cancelled by Fran Duval.') and 'ROOM_' not in body


def test_br18_room11_a_large_request_hears_that_any_room_will_need_approval(client, ada, fran):
    ok(fran.post('/rooms', json={'id': 'R-HALL', 'buildingId': 'B-HQ', 'name': 'Hall', 'floor': 1, 'capacity': 30}))
    book(ada, roomId='R-EMBER', attendeeCount=14)
    off(fran, room='/rooms/R-EMBER')
    assert 'Free at that time: Hall (30 seats, needs approval).' in told(client, 'ada', 'BOOKING_CANCELLED')[0]


# ---------- requests nobody approved are cancelled, after that ----------
@every_way
def test_br18_room11_a_request_is_cancelled_and_told_what_is_free(client, ada, fran, way):
    ok(fran.patch(CEDAR, json={'policies': {'requiresApproval': True}}))
    asked = book(ada, attendees=['U-BO'])
    assert asked['status'] == 'pending'
    assert WAYS[way](fran)['cancelledBookings'] == [asked['id']]
    assert where(ada, asked) == ('R-CEDAR', 'cancelled')
    for who in ('ada', 'bo'):
        assert 'Free at that time: Ember (20 seats), Boreal (8 seats), Atlas (4 seats). You can book one in Find a room.' in told(client, who, 'BOOKING_CANCELLED')[0]


@every_way
def test_room11_confirmed_bookings_go_first_so_a_request_is_told_only_what_is_still_free(client, ada, bo, fran, way):
    ok(fran.patch(CEDAR, json={'policies': {'requiresApproval': True}}))
    asked = book(ada, start='09:00', end='10:00')
    sure = book(bo, requestKey='K2')                      # 10:00-11:00: later in the day, but confirmed
    ok(fran.post(f"/bookings/{sure['id']}/approve"))
    WAYS[way](fran)
    assert where(bo, sure) == ('R-EMBER', 'active')
    [body] = told(client, 'ada', 'BOOKING_CANCELLED')     # Ember needs 15 minutes between meetings, so 09:00-10:00 is gone there
    assert one(ada, asked)['status'] == 'cancelled' and 'Free at that time: Boreal (8 seats), Atlas (4 seats), Dune (2 seats).' in body


# ---------- the date and time ----------
def test_room11_only_what_runs_past_the_moment_goes(ada, fran):
    before = book(ada, start='11:00', end='12:00')
    after = book(ada, start='12:00', end='13:00', requestKey='K2')
    assert off(fran, NOON)['movedBookings'] == [after['id']]
    assert where(ada, before) == ('R-CEDAR', 'active')


def test_room11_later_days_go_too_at_any_hour(ada, fran):
    morning_after = book(ada, date=WEDNESDAY, start='09:00', end='10:00')
    assert off(fran, NOON)['movedBookings'] == [morning_after['id']]
    assert where(ada, morning_after) == ('R-EMBER', 'active')


def test_room10_a_later_first_day_names_and_moves_bookings_before_it(ada, fran):
    held = book(ada)
    refused = assert_error(fran.patch(CEDAR, json={'activeFrom': WEDNESDAY}), 409, 'BOOKINGS_OUTSIDE_DATES')
    assert [d['bookingId'] for d in refused['details']] == [held['id']] and where(ada, held) == ('R-CEDAR', 'active')
    assert ok(fran.patch(CEDAR, params={'cancelOutside': 'true'}, json={'activeFrom': WEDNESDAY}))['movedBookings'] == [held['id']]


def test_room11_changing_something_else_keeps_the_moment(ada, fran):
    off(fran, NOON)
    held = book(ada)
    answer = ok(fran.patch(CEDAR, json={'notes': 'New chairs'}))
    assert (answer['offLimitsFrom'], answer['movedBookings'], where(ada, held)) == (NOON, [], ('R-CEDAR', 'active'))


def test_room11_a_meeting_that_would_run_into_the_moment_moves_too(ada, fran):
    across = book(ada, start='11:30', end='12:15')
    assert off(fran, NOON)['movedBookings'] == [across['id']]


def test_room11_until_the_moment_the_room_can_be_booked_and_from_then_on_not(ada, fran):
    off(fran, NOON)
    assert book(ada, start='11:00', end='12:00')['status'] == 'active'
    for start, end in (('11:45', '12:15'), ('12:00', '13:00')):
        refused = assert_error(ada.post('/bookings', json={'roomId': 'R-CEDAR', 'title': 'Late', 'attendeeCount': 2, 'date': TUESDAY, 'start': start, 'end': end,
                                                           'requestKey': start}), 422, 'ROOM_NOT_BOOKABLE')
        assert refused['message'] == 'Cedar is not available for booking from 05/01/2027 12:00'


def test_cal01_room11_the_day_shows_free_time_up_to_the_moment(ada, fran):
    off(fran, NOON)
    days = {d: ok(ada.get(f'{CEDAR}/schedule', params={'date': d})) for d in (MONDAY, TUESDAY, WEDNESDAY)}
    assert {d: (day['free'], day['unavailableReason']) for d, day in days.items()} == {
        MONDAY: ([{'start': '07:00', 'end': '21:30'}], None), TUESDAY: ([{'start': '07:00', 'end': '12:00'}], None), WEDNESDAY: ([], 'not-bookable')}


def test_room11_without_a_moment_it_is_now_and_a_meeting_under_way_is_left_alone(client, ada, fran):
    running = book(ada, date=MONDAY, start='09:00', end='11:00')
    later = book(ada, date=MONDAY, start='11:00', end='12:00', requestKey='K2')
    set_clock(client, '2027-01-04T09:20')
    answer = off(fran)
    assert (answer['offLimitsFrom'], answer['movedBookings']) == (f'{MONDAY}T09:20', [later['id']])
    assert where(ada, running) == ('R-CEDAR', 'active')


def test_room11_the_moment_is_the_time_of_the_building(fran):
    assert off(fran, room='/rooms/R-FJORD')['offLimitsFrom'] == f'{MONDAY}T09:00'          # Helsinki, while it is 08:00 in Berlin


@pytest.mark.parametrize('time', ['1\u00b2:00', '\u0661\u0662:00', '12:0\u00b3'])
def test_api08_a_time_written_with_other_digits_is_refused_like_any_bad_time(ada, fran, time):
    assert_error(fran.patch(CEDAR, json={'bookable': False, 'offLimitsFrom': f'{TUESDAY}T{time}'}), 400, 'VALIDATION_ERROR')
    assert_error(ada.post('/bookings', json={'roomId': 'R-CEDAR', 'title': 'Odd', 'attendeeCount': 2, 'date': TUESDAY, 'start': time, 'end': '13:00', 'requestKey': 'K'}), 400, 'VALIDATION_ERROR')


def test_room11_now_means_now_also_when_somebody_else_has_set_a_later_moment(ada, fran):
    off(fran, NOON)
    answer = ok(fran.patch(CEDAR, json={'bookable': False, 'offLimitsFrom': None}))
    assert answer['offLimitsFrom'] == f'{MONDAY}T08:00'


def test_room11_an_earlier_moment_moves_more_and_a_later_one_moves_nothing_back(ada, fran):
    held = book(ada)
    assert off(fran, NOON)['movedBookings'] == []
    assert ok(fran.patch(CEDAR, json={'offLimitsFrom': f'{TUESDAY}T10:30'}))['movedBookings'] == [held['id']]
    assert ok(fran.patch(CEDAR, json={'offLimitsFrom': NOON}))['movedBookings'] == []
    assert where(ada, held) == ('R-EMBER', 'active')


def test_br22_room11_an_earlier_moment_withdraws_an_offer_that_now_runs_past_it(ada, bo, fran):
    held = book(ada)
    ok(bo.post('/waitlist', json={'roomId': 'R-CEDAR', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}))
    off(fran, NOON)
    ok(ada.post(f"/bookings/{held['id']}/cancel"))
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['offered']          # still before the moment
    ok(fran.patch(CEDAR, json={'offLimitsFrom': f'{TUESDAY}T10:30'}))
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['waiting']


def test_room11_on_again_the_moment_is_gone_and_moved_bookings_stay_where_they_are(ada, fran):
    held = book(ada)
    off(fran)
    again = ok(fran.patch(CEDAR, json={'bookable': True}))
    assert (again['bookable'], again['offLimitsFrom']) == (True, None)
    assert where(ada, held) == ('R-EMBER', 'active')
    assert book(ada, requestKey='K2', start='14:00', end='15:00')['roomId'] == 'R-CEDAR'


@pytest.mark.parametrize('body', [
    {'bookable': True, 'offLimitsFrom': NOON}, {'offLimitsFrom': NOON},          # a room that can be booked has no such moment
    {'bookable': False, 'offLimitsFrom': TUESDAY}, {'bookable': False, 'offLimitsFrom': '05/01/2027 12:00'},
    {'bookable': False, 'offLimitsFrom': f'{TUESDAY}T25:00'}, {'bookable': False, 'offLimitsFrom': '2027-02-30T12:00'}, {'bookable': False, 'offLimitsFrom': 5}])
def test_room11_a_bad_moment_changes_nothing(ada, fran, body):
    held = book(ada)
    before = ok(fran.get(CEDAR))
    assert_error(fran.patch(CEDAR, json=body), 400, 'VALIDATION_ERROR')
    assert ok(fran.get(CEDAR)) == before and where(ada, held) == ('R-CEDAR', 'active')
