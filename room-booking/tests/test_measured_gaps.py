"""Rules that a random sample of small bugs (seed 2, 2026-12-27) showed nobody checked. Expected values come from
REQUIREMENTS.md; the name says which rule. Each was replayed against the bug that had got past the tests."""
import csv
import io
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from booking.api import create_app

from .conftest import MONDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox, set_clock

SUNDAY = '2027-01-10'
SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def waits(user):
    return [e['status'] for e in ok(user.get('/me/waitlist'))['entries']]


# ---------- signing in ----------
@pytest.mark.parametrize('base, headers, secure', [('http://testserver', {}, False), ('https://testserver', {}, True),
                                                   ('http://testserver', {'X-Forwarded-Proto': 'https'}, True)])
def test_auth01_sec_a02_the_session_cookie_stays_on_https_once_there(settings, base, headers, secure):
    with TestClient(create_app(settings), base_url=base) as client:
        answer = client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'}, headers=headers)
        assert answer.status_code == 200
        parts = {p.strip().lower() for p in answer.headers['set-cookie'].split(';')}
        assert ('secure' in parts) is secure and 'httponly' in parts


def test_auth04_a_locked_account_says_how_long_to_wait_and_never_less_than_a_minute(client):
    def attempt(password='wrong-password'):
        return client.post('/api/v1/auth/login', json={'username': 'ada', 'password': password})
    for _ in range(5):
        attempt()
    for now, seconds in (('2027-01-04T08:00', 900), ('2027-01-04T08:10', 300), ('2027-01-04T08:14', 60)):
        set_clock(client, now)
        assert assert_error(attempt('ada-demo-pass'), 423, 'ACCOUNT_LOCKED')['details'] == [{'retryAfterSeconds': seconds}]
    set_clock(client, '2027-01-04T08:15')
    assert attempt('ada-demo-pass').status_code == 200


@pytest.mark.parametrize('length, accepted', [(9, False), (10, True), (128, True), (129, False)])
def test_auth06_a_password_has_10_to_128_characters(fran, length, accepted):
    answer = fran.post('/users', json={'username': 'dee', 'displayName': 'Dee', 'role': 'employee', 'password': 'x' * length})
    assert answer.status_code == (201 if accepted else 400)


# ---------- people ----------
def test_auth06_deactivating_one_person_cancels_only_their_bookings(ada, bo, fran):
    mine = ok(bo.post('/bookings', json=booking()))
    others = [ok(user.post('/bookings', json=booking(roomId=room, requestKey=room))) for user, room in ((ada, 'R-CEDAR'), (fran, 'R-EMBER'))]
    assert ok(fran.patch('/users/U-BO', json={'active': False}))['cancelledBookings'] == [mine['id']]
    assert [ok(fran.get(f"/bookings/{b['id']}"))['status'] for b in (mine, *others)] == ['cancelled', 'active', 'active']


def test_auth06_a_person_shows_exactly_their_own_assistants(fran):
    ok(fran.patch('/users/U-FRAN', json={'delegates': ['U-CY']}))
    people = {u['id']: ([d['id'] for d in u['delegates']], [d['id'] for d in u['delegators']]) for u in ok(fran.get('/users'))['users']}
    assert people == {'U-ADA': (['U-CY'], []), 'U-BO': ([], []), 'U-CY': ([], ['U-ADA', 'U-FRAN']), 'U-FRAN': (['U-CY'], []), 'U-AUD': ([], [])}


@pytest.mark.parametrize('path', ['/users/U-BO', '/rooms/R-CEDAR', '/buildings/B-HQ', '/settings', '/buildings/B-HQ/floors/1'])
def test_an_empty_change_is_refused_and_leaves_no_audit_entry(fran, path):
    before = len(ok(fran.get('/audit'))['entries'])
    assert_error(fran.patch(path, json={}), 400, 'VALIDATION_ERROR')
    assert len(ok(fran.get('/audit'))['entries']) == before


def test_br14_the_organizer_must_be_named_by_an_id(fran):
    assert assert_error(fran.post('/bookings', json=booking(organizerId=5)), 400, 'VALIDATION_ERROR')['details'][0]['field'] == 'organizerId'


# ---------- rooms ----------
@pytest.mark.parametrize('minutes, accepted', [(0, True), (5, True), (60, True), (65, False), (-5, False), (7, False)])
def test_br20_the_cleaning_buffer_is_0_to_60_minutes_in_steps_of_5(fran, minutes, accepted):
    answer = fran.patch('/rooms/R-CEDAR', json={'policies': {'bufferMinutes': minutes}})
    assert answer.status_code == (200 if accepted else 400)
    assert ok(fran.get('/rooms/R-CEDAR'))['policies']['bufferMinutes'] == (minutes if accepted else 0)


def test_room07_a_restricted_room_names_at_least_one_role_and_null_opens_it(ada, fran):
    assert ok(fran.patch('/rooms/R-CEDAR', json={'policies': {'allowedRoles': ['assistant']}}))['policies']['allowedRoles'] == ['assistant']
    assert_error(ada.post('/bookings', json=booking(roomId='R-CEDAR')), 403, 'ROOM_RESTRICTED')
    assert_error(fran.patch('/rooms/R-CEDAR', json={'policies': {'allowedRoles': []}}), 400, 'VALIDATION_ERROR')
    assert ok(fran.patch('/rooms/R-CEDAR', json={'policies': {'allowedRoles': None}}))['policies']['allowedRoles'] is None
    ok(ada.post('/bookings', json=booking(roomId='R-CEDAR')))


def test_room04_fewer_seats_warns_only_about_this_rooms_future_bookings(client, ada, bo, fran):
    big = ok(ada.post('/bookings', json=booking(attendeeCount=6)))
    ok(ada.post('/bookings', json=booking(attendeeCount=2, date=WEDNESDAY, requestKey='small')))
    ok(bo.post('/bookings', json=booking(roomId='R-CEDAR', attendeeCount=10, requestKey='other room')))
    gone = ok(bo.post('/bookings', json=booking(attendeeCount=7, date=WEDNESDAY, start='14:00', end='15:00', requestKey='gone')))
    ok(bo.post(f"/bookings/{gone['id']}/cancel"))
    warned = assert_error(fran.patch('/rooms/R-BOREAL', json={'capacity': 4}), 409, 'CAPACITY_BELOW_BOOKINGS')
    assert warned['details'] == [{'bookingId': big['id']}]


def test_room06_maintenance_refuses_a_field_it_does_not_know(fran):
    body = {'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'reason': 'Paint', 'cancelAll': True}
    assert_error(fran.post('/rooms/R-BOREAL/maintenance', json=body), 400, 'UNKNOWN_FIELD')
    assert ok(fran.get('/rooms/R-BOREAL/maintenance'))['maintenance'] == []


# ---------- searching ----------
def test_srch07_the_last_slot_of_the_day_is_found_and_ends_at_closing(fran):
    ok(fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=1, start='07:00', end='20:30')))
    slots = ok(fran.get('/find-time', params={'from': TUESDAY, 'to': TUESDAY, 'duration': 60, 'roomIds': 'R-ATLAS'}))['slots']
    assert [(s['start'], s['end']) for s in slots] == [('20:30', '21:30')]


def test_srch04_the_other_time_is_found_on_whichever_side_of_the_day_is_free(ada, fran):
    """The search goes on in one direction after the other end of the day is reached."""
    window = {'date': TUESDAY, 'start': '08:00', 'end': '09:00', 'q': 'atlas'}
    ok(fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=1, start='07:00', end='16:00')))
    assert [(s['start'], s['end']) for s in ok(ada.get('/rooms', params=window))['suggestions']] == [('16:00', '17:00')]
    ok(fran.post('/bookings', json=booking(roomId='R-CEDAR', attendeeCount=1, start='12:00', end='21:30', requestKey='late')))
    late = {'date': TUESDAY, 'start': '20:00', 'end': '21:00', 'q': 'cedar'}
    assert [(s['start'], s['end']) for s in ok(ada.get('/rooms', params=late))['suggestions']] == [('11:00', '12:00')]


# ---------- the waitlist hears about every way a slot gets free (BR-22) ----------
@pytest.fixture
def held_and_waiting(ada, bo):
    held = ok(ada.post('/bookings', json=booking()))
    ok(bo.post('/waitlist', json=SLOT))
    assert waits(bo) == ['waiting']
    return held


def test_br22_a_moved_booking_frees_its_old_slot(ada, bo, held_and_waiting):
    ok(ada.patch(f"/bookings/{held_and_waiting['id']}", json={'date': WEDNESDAY}))
    assert waits(bo) == ['offered']


def test_br22_a_booking_ended_sooner_frees_the_rest(client, ada, bo):
    held = ok(ada.post('/bookings', json=booking(start='09:00', end='12:00', date=MONDAY)))
    ok(bo.post('/waitlist', json=SLOT | {'date': MONDAY, 'start': '11:00', 'end': '12:00'}))
    set_clock(client, '2027-01-04T10:00')
    ok(ada.post(f"/bookings/{held['id']}/end"))
    assert waits(bo) == ['offered']


def test_br22_room06_maintenance_that_is_lifted_frees_the_slot(ada, bo, fran, held_and_waiting):
    block = ok(fran.post('/rooms/R-BOREAL/maintenance', params={'cancelOverlapping': 'true'}, json={'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'reason': 'Paint'}))
    assert waits(bo) == ['waiting']
    ok(fran.delete(f"/maintenance/{block['maintenance']['id']}"))
    assert waits(bo) == ['offered']


def test_br22_an_offer_can_be_claimed_up_to_its_last_minute_and_the_claim_is_logged(client, ada, bo, fran, held_and_waiting):
    ok(ada.post(f"/bookings/{held_and_waiting['id']}/cancel"))
    [entry] = ok(bo.get('/me/waitlist'))['entries']
    set_clock(client, '2027-01-04T08:30')
    booked = ok(bo.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Mine', 'attendeeCount': 2, 'requestKey': 'c'}))
    [logged] = [e for e in ok(fran.get('/audit', params={'entity': 'waitlist'}))['entries'] if e['action'] == 'WAITLIST_CLAIMED']
    assert (logged['actor'], logged['entityId'], logged['after']) == ('U-BO', entry['id'], {'status': 'claimed', 'bookingId': booked['id']})


def test_br22_a_minute_later_it_is_too_late(client, ada, bo, held_and_waiting):
    ok(ada.post(f"/bookings/{held_and_waiting['id']}/cancel"))
    [entry] = ok(bo.get('/me/waitlist'))['entries']
    set_clock(client, '2027-01-04T08:31')
    assert_error(bo.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Mine', 'attendeeCount': 2, 'requestKey': 'c'}), 409, 'OFFER_EXPIRED')


# ---------- notifications ----------
def test_notif03_mark_all_read_empties_the_unread_count_of_that_person_only(ada, bo):
    ok(ada.post('/bookings', json=booking(attendees=['U-BO'])))
    assert [ok(u.get('/me/notifications'))['unread'] for u in (ada, bo)] == [1, 1]
    ok(ada.post('/me/notifications/read-all'))
    assert [ok(u.get('/me/notifications'))['unread'] for u in (ada, bo)] == [0, 1]
    assert ok(ada.get('/me/notifications'))['notifications'][0]['readAt'] is not None


def test_notif04_the_preferences_say_which_types_cannot_be_switched_off(ada):
    shown = {p['type']: (p['enabled'], p['mandatory']) for p in ok(ada.get('/me/notification-preferences'))['preferences']}
    always = {'BOOKING_APPROVED', 'BOOKING_REJECTED', 'BOOKING_RELEASED', 'SUPPORT_REPLY', 'PERMISSIONS_CHANGED', 'PASSWORD_RESET', 'DELEGATION_CHANGED'}
    assert shown == {kind: (True, kind in always) for kind in shown} and always < set(shown)
    ok(ada.put('/me/notification-preferences', json={'BOOKING_CREATED': False}))
    assert {p['type'] for p in ok(ada.get('/me/notification-preferences'))['preferences'] if not p['enabled']} == {'BOOKING_CREATED'}


# ---------- support ----------
def test_sup06_an_admins_own_request_stays_open_when_they_write_again(fran):
    asked = ok(fran.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Cold', 'message': 'Brr', 'requestKey': 'S1'}))
    assert ok(fran.post(f"/support/requests/{asked['id']}/messages", json={'message': 'Still cold'}))['status'] == 'open'


# ---------- lists, reports, errors ----------
def test_api04_a_last_page_that_is_exactly_full_has_no_next_page(ada):
    for n in range(4):
        ok(ada.post('/bookings', json=booking(start=f'{10 + n}:00', end=f'{10 + n}:30', requestKey=f'K{n}')))
    first = ok(ada.get('/bookings', params={'limit': 2}))
    second = ok(ada.get('/bookings', params={'limit': 2, 'cursor': first['nextCursor']}))
    assert len(second['bookings']) == 2 and second['nextCursor'] is None
    assert ok(ada.get('/bookings', params={'limit': 4}))['nextCursor'] is None


@pytest.mark.parametrize('released_at, minutes', [('2027-01-04T10:15', 15), ('2027-01-04T10:16', 16), ('2027-01-04T11:30', 60)])
def test_rpt01_a_no_show_counts_as_booked_until_it_was_released(client, ada, fran, released_at, minutes):
    ok(ada.post('/bookings', json=booking(date=MONDAY)))
    set_clock(client, released_at)
    client.post('/api/v1/test/jobs/release-no-shows/run')
    [row] = ok(fran.get('/reports/utilization', params={'from': MONDAY, 'to': SUNDAY, 'roomId': 'R-BOREAL'}))['rows']
    assert (row['bookedMinutes'], row['checkedInMinutes']) == (minutes if minutes >= 15 else 0, 0)


def test_aud03_the_csv_holds_the_values_before_and_after_in_a_fixed_order(fran):
    ok(fran.patch('/rooms/R-CEDAR', json={'capacity': 20}))
    [row] = [r for r in csv.DictReader(io.StringIO(fran.get('/audit', params={'format': 'csv'}).text)) if r['action'] == 'ROOM_UPDATED']
    before, after = json.loads(row['before']), json.loads(row['after'])
    assert (before['capacity'], after['capacity']) == (12, 20)
    assert list(before) == sorted(before) and list(after) == sorted(after)          # so two exports can be compared line by line


def test_api05_a_request_id_of_one_to_64_signs_is_echoed(ada):
    for sent, echoed in (('a', True), ('a' * 64, True), ('a' * 65, False)):
        assert (ada.get('/rooms', headers={'X-Request-Id': sent}).headers['X-Request-Id'] == sent) is echoed


def test_api03_a_wrong_method_and_a_wrong_address_have_their_own_codes(ada):
    assert_error(ada.put('/rooms'), 405, 'METHOD_NOT_ALLOWED')
    assert_error(ada.get('/no-such-thing'), 404, 'NOT_FOUND')


def test_api03_a_wrong_query_value_names_the_parameter(ada):
    assert [d['field'] for d in assert_error(ada.get('/rooms', params={'floor': 'top'}), 400, 'VALIDATION_ERROR')['details']] == ['floor']


def test_br16_too_few_people_says_how_many_are_needed(ada):
    error = assert_error(ada.post('/bookings', json=booking(attendees=['U-BO', 'U-CY'], attendeeCount=2)), 422, 'ATTENDEE_COUNT_TOO_LOW')
    assert 'at least 3: the organizer plus 2 listed attendees' in error['message']


def test_br18_a_moved_booking_that_needs_approval_again_reaches_the_approvers(client, ada, fran):
    held = ok(ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)))
    ok(fran.post(f"/bookings/{held['id']}/approve"))
    asked = len(outbox(client, recipient='U-FRAN', type='BOOKING_PENDING'))
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'date': WEDNESDAY}))['status'] == 'pending'
    assert len(outbox(client, recipient='U-FRAN', type='BOOKING_PENDING')) == asked + 1


# ---------- when the database cannot be used ----------
def test_nfr17_a_database_somebody_else_locks_answers_503_and_changes_nothing(settings, ada, monkeypatch):
    real = sqlite3.connect
    other = real(settings.db_path, isolation_level=None)
    other.execute('BEGIN IMMEDIATE')
    try:
        with monkeypatch.context() as patch:          # not the ten seconds of real life
            patch.setattr(sqlite3, 'connect', lambda path, **options: real(path, **options | {'timeout': 0.05}))
            answer = ada.post('/bookings', json=booking())
        assert assert_error(answer, 503, 'STORAGE_UNAVAILABLE')['message'] == 'The database is unavailable; nothing was changed'
    finally:
        other.execute('ROLLBACK')
        other.close()
    assert ok(ada.get('/bookings'))['bookings'] == []
    ok(ada.post('/bookings', json=booking()))          # and it works again afterwards


def test_nfr17_a_database_that_is_gone_answers_503(client, monkeypatch):
    def gone(*args, **options):
        raise sqlite3.OperationalError('unable to open database file')
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, 'connect', gone)
        answer = client.get('/api/v1/rooms', headers={'Authorization': 'Bearer rbt_any'})
    assert_error(answer, 503, 'STORAGE_UNAVAILABLE')
