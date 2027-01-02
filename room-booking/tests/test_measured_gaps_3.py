"""Rules that a third random sample of small bugs (seed 3, 2026-12-28) showed nobody checked on the server. Expected values
come from REQUIREMENTS.md; the name says which rule. The calendar link has a file of its own: test_calendar_link.py."""
import csv
import io
import sqlite3

import pytest

from .conftest import MONDAY, TUESDAY, assert_error, booking, outbox, set_clock

SLOT = {'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def logged(fran, action, **params):
    return ok(fran.get('/audit', params={'action': action, **params}))['entries']


# ---------- the audit log ----------
def test_aud01_joining_a_waitlist_is_logged_with_who_and_what(ada, bo, fran):
    ok(ada.post('/bookings', json=booking()))
    entry = ok(bo.post('/waitlist', json={'roomId': 'R-BOREAL', **SLOT}))
    [line] = logged(fran, 'WAITLIST_JOINED')
    assert (line['actor'], line['entity'], line['entityId'], line['before']) == ('U-BO', 'waitlist', entry['id'], None)
    assert [line['after'][k] for k in ('roomId', 'date', 'start', 'end', 'status')] == ['R-BOREAL', TUESDAY, '10:00', '11:00', 'waiting']


@pytest.mark.parametrize('how, reason', [('closure', 'CLOSURE'), ('room', 'ROOM_DEACTIVATED'), ('person', 'USER_DEACTIVATED')])
def test_aud01_br21_a_booking_cancelled_by_a_change_elsewhere_is_logged_under_who_made_that_change(ada, fran, how, reason):
    held = ok(ada.post('/bookings', json=booking()))
    if how == 'room':          # a whole building out of rooms: nowhere to move to
        for room in ('R-ATLAS', 'R-CEDAR', 'R-DUNE', 'R-EMBER'):
            ok(fran.post(f'/rooms/{room}/deactivate'))
    if how == 'closure':
        ok(fran.post('/buildings/B-HQ/closures?confirm=true', json={'name': 'Moving day', 'date': TUESDAY}))
    elif how == 'room':
        ok(fran.post('/rooms/R-BOREAL/deactivate'))
    else:
        ok(fran.patch('/users/U-ADA', json={'active': False}))
    [line] = logged(fran, 'BOOKING_CANCELLED')
    assert (line['actor'], line['entityId']) == ('U-FRAN', held['id'])
    assert (line['before']['status'], line['after']['status'], line['after']['cancelReason']) == ('active', 'cancelled', reason)


def test_auth07_when_an_assistant_leaves_the_log_names_whom_they_booked_for(fran):
    ok(fran.patch('/users/U-CY', json={'active': False}))
    [line] = logged(fran, 'USER_UPDATED', entityId='U-CY')
    assert line['after']['endedDelegations'] == [{'principalId': 'U-ADA', 'assistantId': 'U-CY'}]


def test_bk09_invited_colleagues_are_shown_by_name(ada):
    held = ok(ada.post('/bookings', json=booking(attendees=['U-BO', 'U-CY'])))
    people = {(a['id'], a['displayName']) for a in ok(ada.get(f"/bookings/{held['id']}"))['attendees']}
    assert people == {(u['id'], u['displayName']) for u in ok(ada.get('/users/directory'))['users'] if u['id'] in ('U-BO', 'U-CY')}
    assert all(name != who for who, name in people)


# ---------- the waitlist ----------
def test_br22_auth06_a_booking_that_ends_because_its_organizer_leaves_goes_to_the_next_in_line(client, ada, bo, fran):
    ok(ada.post('/bookings', json=booking()))
    ok(bo.post('/waitlist', json={'roomId': 'R-BOREAL', **SLOT}))
    ok(fran.patch('/users/U-ADA', json={'active': False}))
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['offered']
    assert [n['recipientId'] for n in outbox(client) if n['type'] == 'WAITLIST_OFFER'] == ['U-BO']


# ---------- accounts ----------
def test_auth04_a_good_sign_in_starts_the_count_of_failures_again(client):
    def attempt(password):
        return client.post('/api/v1/auth/login', json={'username': 'ada', 'password': password}).status_code
    assert [attempt('wrong-password') for _ in range(4)] == [401] * 4
    assert attempt('ada-demo-pass') == 200
    assert [attempt('wrong-password') for _ in range(4)] == [401] * 4
    assert attempt('ada-demo-pass') == 200, 'eight failures, but never five without a good sign-in between them'


@pytest.mark.parametrize('role', ['boss', 'ADMIN', '', None, 1])
def test_auth06_an_account_needs_one_of_the_known_roles(fran, role):
    answer = fran.post('/users', json={'username': 'dee', 'displayName': 'Dee', 'role': role, 'password': 'a-long-password'})
    error = assert_error(answer, 400, 'VALIDATION_ERROR')
    assert error['details'][0]['field'] == 'role'
    assert 'dee' not in [u['username'] for u in ok(fran.get('/users'))['users']]


def test_auth05_a_key_says_when_it_was_last_used(client, ada):
    made = ok(ada.post('/me/tokens', json={'name': 'nightly script'}))

    def last_used():
        [key] = [t for t in ok(ada.get('/me/tokens'))['tokens'] if t['id'] == made['id']]
        return key['lastUsedAt']
    assert last_used() is None
    set_clock(client, '2027-01-04T09:30')
    assert client.get('/api/v1/auth/me', headers={'Authorization': f"Bearer {made['token']}"}).status_code == 200
    assert last_used() == '2027-01-04T08:30:00+00:00'                                       # 09:30 in Berlin


def test_auth03_somebody_who_became_an_auditor_can_no_longer_cancel_their_old_series(ada, bo, fran):
    made = ok(bo.post('/series', json=booking(recurrence={'frequency': 'weekly', 'weekdays': [1], 'count': 2}, mode='all_or_nothing')))
    series = made['seriesId'] if 'seriesId' in made else made['series']['id']
    ok(fran.patch('/users/U-BO', json={'role': 'auditor'}))
    assert_error(bo.post(f'/series/{series}/cancel', json={'scope': 'all'}), 403, 'FORBIDDEN')
    assert {b['status'] for b in ok(fran.get('/bookings', params={'organizer': 'U-BO'}))['bookings']} == {'active'}


# ---------- rooms and search ----------
@pytest.mark.parametrize('length, accepted', [(500, True), (501, False)])
def test_room01_notes_may_have_500_characters(fran, length, accepted):
    answer = fran.patch('/rooms/R-BOREAL', json={'notes': 'x' * length})
    if accepted:
        assert ok(answer)['notes'] == 'x' * length
    else:
        assert assert_error(answer, 400, 'VALIDATION_ERROR')['details'][0]['field'] == 'notes'


def test_room10_a_room_can_be_open_for_a_single_day(ada, fran):
    ok(fran.patch('/rooms/R-BOREAL', json={'activeFrom': TUESDAY, 'activeTo': TUESDAY}))
    ok(ada.post('/bookings', json=booking()))
    assert_error(ada.post('/bookings', json=booking(date='2027-01-06', requestKey='next')), 422, 'ROOM_OUTSIDE_DATES')


def test_srch08_rooms_are_called_similar_only_when_a_text_was_searched_for(ada):
    assert ok(ada.get('/rooms'))['similar'] is False
    assert ok(ada.get('/rooms', params={'q': 'boreel'}))['similar'] is True


def suggestions(user, **params):
    return ok(user.get('/rooms', params=SLOT | params))['suggestions']


def test_srch04_a_free_room_that_lacks_one_feature_is_suggested_and_named(fran):
    """Only Cedar and Ember at Harbour have a projector and a whiteboard. Boreal is free and lacks the projector, Atlas lacks both."""
    for room in ('R-CEDAR', 'R-EMBER'):
        ok(fran.post('/bookings', json=booking(roomId=room, requestKey=room)))
    offered = suggestions(fran, equipment='projector,whiteboard', buildingId='B-HQ')
    assert [(s['type'], s['roomId'], s.get('missing')) for s in offered] == [
        ('other-time', 'R-CEDAR', None), ('other-time', 'R-EMBER', None), ('missing-feature', 'R-BOREAL', 'projector')]
    assert (offered[2]['date'], offered[2]['start'], offered[2]['end']) == (TUESDAY, '10:00', '11:00')
    ok(fran.post('/bookings', json=booking(requestKey='boreal')))
    assert [s['roomId'] for s in suggestions(fran, equipment='projector,whiteboard', buildingId='B-HQ')] == ['R-CEDAR', 'R-EMBER'], 'Boreal is busy too'


def test_srch04_there_are_never_more_than_3_suggestions(fran):
    """Three rooms are free at another time; Atlas and Dune, free now, lack only the whiteboard. That would make five."""
    for room in ('R-BOREAL', 'R-CEDAR', 'R-EMBER'):
        ok(fran.post('/bookings', json=booking(roomId=room, requestKey=room)))
    assert [(s['type'], s['roomId']) for s in suggestions(fran, equipment='whiteboard', buildingId='B-HQ')] == [
        ('other-time', 'R-BOREAL'), ('other-time', 'R-CEDAR'), ('other-time', 'R-EMBER')]


# ---------- exports ----------
@pytest.mark.parametrize('kind', ['utilization', 'right-sizing', 'no-shows'])
def test_rpt04_sec_a03_a_room_name_cannot_run_as_a_formula_in_a_report(client, fran, kind):
    """SEC-A03 (CSV injection): a cell that starts like a formula gets a quote in front; numbers stay numbers."""
    ok(fran.patch('/rooms/R-BOREAL', json={'name': '=1+1'}))
    held = ok(fran.post('/bookings', json=booking(date=MONDAY)))
    set_clock(client, '2027-01-04T10:00')
    ok(fran.post(f"/bookings/{held['id']}/check-in"))
    text = fran.get(f'/reports/{kind}', params={'from': MONDAY, 'to': MONDAY, 'format': 'csv'}).text
    [row] = [r for r in csv.DictReader(io.StringIO(text)) if 'R-BOREAL' in (r.get('roomId'), r.get('id'))]
    assert row.get('roomName', row.get('name')) == "'=1+1"


# ---------- support ----------
def test_sup05_nothing_is_said_to_be_hidden_when_closed_requests_are_shown(ada, fran):
    made = ok(ada.post('/support/requests', json={'topic': 'OTHER', 'subject': 'Lost scarf', 'message': 'Red.', 'requestKey': 's1'}))
    ok(ada.post(f"/support/requests/{made['id']}/close"))

    def hidden(**params):
        answer = ok(fran.get('/support/inbox', params=params))
        return len(answer['requests']), answer['hiddenClosed']
    assert hidden() == (0, 1)
    assert hidden(includeClosed='true') == (1, 0)
    assert hidden(status='closed') == (1, 0)


# ---------- when the database fails ----------
def test_nfr17_a_read_that_fails_answers_503_and_the_app_keeps_serving(client, settings, ada):
    with sqlite3.connect(settings.db_path) as damaged:
        damaged.execute('ALTER TABLE floors RENAME TO floors_lost')
    assert assert_error(ada.get('/floors'), 503, 'STORAGE_UNAVAILABLE')['message'] == 'The database is unavailable; nothing was changed'
    with sqlite3.connect(settings.db_path) as repaired:
        repaired.execute('ALTER TABLE floors_lost RENAME TO floors')
    assert ok(ada.get('/floors'))['floors'] != []
