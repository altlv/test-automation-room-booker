"""Worked solutions to the pytest exercises in EXERCISES.md. SPOILERS: try the exercise first.

They run with the rest of the suite, so a solution that stops matching the app fails here.
"""
import pytest

from tests.conftest import MONDAY, assert_error, booking, outbox, run_job, set_clock


# ---------- exercise 4: capacity ----------
@pytest.mark.parametrize('people, accepted', [(1, True), (2, True), (3, False)])
def test_solution4_br04_dune_takes_up_to_its_two_seats(ada, people, accepted):
    response = ada.post('/bookings', json=booking(roomId='R-DUNE', attendeeCount=people))
    if accepted:
        assert response.status_code == 201
        assert ada.get(f"/bookings/{response.json()['id']}").json()['attendeeCount'] == people
    else:
        assert_error(response, 422, 'CAPACITY_EXCEEDED')
        assert ada.get('/bookings', params={'mine': 'true'}).json()['bookings'] == []


# ---------- exercise 5: back to back, and the cleaning buffer ----------
@pytest.mark.parametrize('room, start, end, accepted', [
    ('R-ATLAS', '11:00', '12:00', True),       # no buffer: back to back is fine
    ('R-ATLAS', '10:45', '11:45', False),      # one slot of overlap
    ('R-EMBER', '11:00', '12:00', False),      # Ember is being cleaned until 11:15
    ('R-EMBER', '11:15', '12:15', True),       # the first start after cleaning
    ('R-EMBER', '09:00', '10:00', False),      # cleaning after THIS booking would run into the first one
    ('R-EMBER', '08:45', '09:45', True),
])
def test_solution5_br10_br20_bookings_next_to_each_other(ada, bo, room, start, end, accepted):
    assert ada.post('/bookings', json=booking(roomId=room, start='10:00', end='11:00')).status_code == 201
    response = bo.post('/bookings', json=booking(roomId=room, start=start, end=end, requestKey='next'))
    if accepted:
        assert response.status_code == 201
    else:
        assert_error(response, 409, 'BOOKING_CONFLICT')


# ---------- exercise 6: time ----------
def test_solution6_chk02_a_no_show_frees_the_room_after_15_minutes_and_ada_is_told(client, ada, bo):
    booked = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:14')
    run_job(client, 'release-no-shows')
    assert ada.get(f"/bookings/{booked['id']}").json()['status'] == 'active'       # one minute too early
    set_clock(client, '2027-01-04T10:15')
    run_job(client, 'release-no-shows')
    assert ada.get(f"/bookings/{booked['id']}").json()['status'] == 'released'
    assert len(outbox(client, recipient='ada', type='BOOKING_RELEASED')) == 1
    again = booking(date=MONDAY, start='10:30', end='11:00', requestKey='second')
    assert bo.post('/bookings', json=again).status_code == 201                      # the room really is free


# ---------- exercise 7: who may read what ----------
@pytest.mark.parametrize('reader, allowed', [('ada', True), ('fran', True), ('bo', False), ('cy', False), ('aud', False)])
def test_solution7_sup02_only_the_requester_and_admins_read_a_support_request(ada, as_user, reader, allowed):
    created = ada.post('/support/requests', json={'topic': 'OTHER', 'subject': 'Lamp', 'message': 'It flickers.', 'requestKey': 'S1'})
    assert created.status_code == 201, created.text
    response = as_user(reader).get(f"/support/requests/{created.json()['id']}")
    if allowed:
        assert response.json()['messages'][0]['body'] == 'It flickers.'
    else:
        assert_error(response, 404)                    # 404, not 403: it must not even confirm the request exists
        assert 'flickers' not in response.text


# ---------- exercise 13: an open question ----------
def test_solution13_reopening_from_a_stale_page_undoes_a_newer_close(ada, fran):
    """Shows what happens today, not what should: see the discussion in SOLUTIONS.md."""
    request = ada.post('/support/requests', json={'topic': 'OTHER', 'subject': 'Lamp', 'message': 'It flickers.', 'requestKey': 'S1'}).json()
    path = f"/support/requests/{request['id']}"
    stale = fran.post(f'{path}/close', json={'resolution': 'First try.'}).json()      # what the first admin still sees
    fran.post(f'{path}/reopen')
    fran.post(f'{path}/close', json={'resolution': 'Lamp replaced.'})                 # what the second admin did since
    reopened = fran.post(f'{path}/reopen', headers={'If-Match': f'"{stale["version"]}"'})
    assert (reopened.status_code, reopened.json()['status']) == (200, 'open')          # no 412: the stale version is ignored
