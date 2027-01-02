"""The owner's rule of 31 December 2026 that only admins approve their own requests (BR-18), and moving a booking to another
room (BR-13). What happens when a room goes off limits is in test_room_off_limits.py. Expected values: REQUIREMENTS.md."""
import pytest

from .conftest import TUESDAY, assert_error, booking, outbox

CEDAR = '/rooms/R-CEDAR'          # 12 seats; projector, whiteboard, video


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def book(user, **values):
    return ok(user.post('/bookings', json=booking(**({'roomId': 'R-CEDAR', 'attendeeCount': 2} | values))))


def switch(fran, on, room=CEDAR):
    ok(fran.patch(room, json={'bookable': on}))


def others(user, held):
    return [r['roomId'] for r in ok(user.get(f"/bookings/{held['id']}/other-rooms"))['rooms']]


def told(client, who, subject):
    return [n['body'] for n in outbox(client, recipient=who) if n['subject'].startswith(subject)]


# ---------- BR-18: your own request ----------
@pytest.mark.parametrize('values, booker', [({}, 'bo'), ({'organizerId': 'U-ADA'}, 'cy')])
def test_br18_nobody_approves_what_they_organize_or_made_for_somebody(bo, cy, fran, values, booker):
    me = {'bo': bo, 'cy': cy}[booker]
    ok(fran.patch(f'/users/U-{booker.upper()}', json={'permissions': ['approvals']}))
    held = book(me, roomId='R-AURORA', **values)
    assert_error(me.post(f"/bookings/{held['id']}/approve"), 403, 'FORBIDDEN')
    assert ok(me.get(f"/bookings/{held['id']}"))['status'] == 'pending'
    assert ok(fran.post(f"/bookings/{held['id']}/approve"))['status'] == 'active'


def test_br18_nobody_approves_what_an_assistant_asked_for_in_their_name(ada, cy, fran):
    ok(fran.patch('/users/U-ADA', json={'permissions': ['approvals']}))
    held = book(cy, roomId='R-AURORA', organizerId='U-ADA')
    assert_error(ada.post(f"/bookings/{held['id']}/approve"), 403, 'FORBIDDEN')


def test_br18_an_admin_approves_their_own_and_a_colleague_approves_somebody_elses(ada, bo, fran):
    own = book(fran, roomId='R-AURORA')
    assert ok(fran.post(f"/bookings/{own['id']}/approve"))['status'] == 'active'
    ok(fran.patch('/users/U-BO', json={'permissions': ['approvals']}))
    hers = book(ada, roomId='R-AURORA', start='14:00', end='15:00', requestKey='K2')
    assert ok(bo.post(f"/bookings/{hers['id']}/approve"))['status'] == 'active'


# ---------- BR-13: to another room ----------
def test_br13_a_booking_moves_to_another_room_and_everyone_invited_is_told(client, ada, bo):
    held = book(ada, attendees=['U-BO'], title='Planning')
    moved = ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-EMBER'}))
    assert (moved['id'], moved['roomId'], moved['date'], moved['start'], moved['end'], moved['status']) == \
        (held['id'], 'R-EMBER', held['date'], held['start'], held['end'], 'active')
    when = f"{held['date']} {held['start']}-{held['end']}"
    for who in ('ada', 'bo'):
        assert f'Planning moved from Cedar, {when} to Ember, {when}.' in told(client, who, 'Changed: Planning')[0]
    entry = ok(ada.get(f"/bookings/{held['id']}/history"))['entries'][-1]
    assert (entry['before']['roomId'], entry['after']['roomId']) == ('R-CEDAR', 'R-EMBER')


def test_br13_the_room_that_is_left_is_free_and_the_new_one_taken(ada, bo):
    held = book(ada)
    ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}))
    assert book(bo, requestKey='K2')['status'] == 'active'
    assert_error(bo.post('/bookings', json=booking(roomId='R-BOREAL', requestKey='K3')), 409, 'BOOKING_CONFLICT')


def test_br13_a_taken_or_switched_off_room_is_refused_and_nothing_moves(ada, bo, fran):
    held = book(ada)
    book(bo, roomId='R-BOREAL', requestKey='K2')
    switch(fran, False, '/rooms/R-EMBER')
    assert_error(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}), 409, 'BOOKING_CONFLICT')
    assert_error(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-EMBER'}), 422, 'ROOM_NOT_BOOKABLE')
    assert ok(ada.get(f"/bookings/{held['id']}"))['roomId'] == 'R-CEDAR'


def test_br13_br18_moving_into_a_room_that_needs_approval_waits_for_it(ada):
    held = book(ada)
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-AURORA'}))['status'] == 'pending'


def test_br13_br22_whoever_waited_for_the_room_that_is_left_gets_the_offer(ada, bo):
    held = book(ada)
    ok(bo.post('/waitlist', json={'roomId': 'R-CEDAR', 'date': held['date'], 'start': held['start'], 'end': held['end']}))
    ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}))
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['offered']


def test_auth03_a_stranger_neither_moves_a_booking_nor_sees_where_it_could_go(ada, bo):
    held = book(ada)
    assert_error(bo.get(f"/bookings/{held['id']}/other-rooms"), 403, 'FORBIDDEN')
    assert_error(bo.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}), 403, 'FORBIDDEN')


def test_br13_a_series_keeps_its_room(ada):
    made = ok(ada.post('/series', json={'roomId': 'R-CEDAR', 'title': 'Stand-up', 'attendeeCount': 2, 'date': TUESDAY, 'start': '09:00', 'end': '09:15',
                                        'recurrence': {'frequency': 'weekly', 'weekdays': [1], 'count': 2}, 'requestKey': 'S1'}))
    assert_error(ada.patch(f"/series/{made['series']['id']}", json={'roomId': 'R-BOREAL'}), 400, 'VALIDATION_ERROR')
