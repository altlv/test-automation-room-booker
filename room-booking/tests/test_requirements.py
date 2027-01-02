"""Requirement checks: each test takes its expected result from REQUIREMENTS.md, quoted in its docstring.

They were added on 2026-12-26 for rules that 240 random code changes showed nothing was checking. The question each test
answers is "does the app do what the requirement says?", so no expected value is copied from what the app returned.
"""
from dataclasses import replace
import time

from fastapi.testclient import TestClient
import pytest

from booking.api import create_app
from booking.config import load_settings
from .conftest import MONDAY, TUESDAY, WEDNESDAY, Api, assert_error, booking, outbox, run_job, set_clock

BOREAL = 'R-BOREAL'


def book(user, key, **overrides):
    response = user.post('/bookings', json=booking(requestKey=key, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


def status_of(user, created):
    return user.get(f"/bookings/{created['id']}").json()['status']


# ---------- ROOM ----------
def test_room06_maintenance_cancels_only_overlapping_bookings_of_that_room_and_day(ada, bo, fran):
    """ROOM-06: a block covers one room for a time range; "existing overlapping bookings are listed ... to cancel or keep"."""
    inside = book(ada, 'in', start='12:30', end='13:30')
    ends_at_the_start = book(ada, 'before', start='11:00', end='12:00')
    starts_at_the_end = book(ada, 'after', start='14:00', end='15:00')
    other_day = book(bo, 'day', date=WEDNESDAY, start='12:30', end='13:30')
    other_room = book(bo, 'room', roomId='R-CEDAR', start='12:30', end='13:30')
    result = fran.post(f'/rooms/{BOREAL}/maintenance?cancelOverlapping=true',
                       json={'date': TUESDAY, 'start': '12:00', 'end': '14:00', 'reason': 'Projector repair'})
    assert result.status_code == 201
    assert [b['id'] for b in result.json()['overlappingBookings']] == [inside['id']]
    assert result.json()['cancelledBookings'] == [inside['id']]
    assert status_of(fran, inside) == 'cancelled'
    assert [status_of(fran, b) for b in (ends_at_the_start, starts_at_the_end, other_day, other_room)] == ['active'] * 4


def test_room05_a_booking_that_starts_this_minute_is_no_longer_a_future_booking(client, ada, fran):
    """ROOM-05: on deactivation "its future bookings" go; a meeting starting now has begun (BR-09, BR-12)."""
    now_starting = book(ada, 'now', date=MONDAY, start='10:00', end='11:00')
    later = book(ada, 'later', date=MONDAY, start='11:00', end='12:00')
    set_clock(client, '2027-01-04T10:00')
    assert fran.post(f'/rooms/{BOREAL}/deactivate').json()['movedBookings'] == [later['id']]
    assert status_of(fran, now_starting) == 'active'


@pytest.mark.parametrize('floor', ['2', 1.5, None, True])
def test_room01_the_floor_is_a_whole_number(fran, floor):
    """ROOM-01: a room has a floor; SRCH-05 and SRCH-06 sort and filter on it, so it must be a number."""
    assert_error(fran.patch(f'/rooms/{BOREAL}', json={'floor': floor}), 400, 'VALIDATION_ERROR')
    assert {r['id']: r['floor'] for r in fran.get('/rooms').json()['rooms']}[BOREAL] == 1


@pytest.mark.parametrize('minutes, accepted', [(870, True), (885, False), (15, True), (0, False)])
def test_room07_longest_booking_can_be_set_from_15_minutes_to_the_whole_day(fran, minutes, accepted):
    """ROOM-07: a room's own maximum duration is 15 minutes to the whole day, 14 h 30."""
    response = fran.patch(f'/rooms/{BOREAL}', json={'policies': {'maxDurationMinutes': minutes}})
    if accepted:
        assert response.status_code == 200 and response.json()['policies']['maxDurationMinutes'] == minutes
        stored = {r['id']: r for r in fran.get('/rooms').json()['rooms']}[BOREAL]
        assert stored['policies']['maxDurationMinutes'] == minutes
    else:
        assert_error(response, 400, 'VALIDATION_ERROR')


def test_room07_a_meeting_over_the_rooms_limit_is_refused_and_told_the_limit(ada, fran):
    """ROOM-07 and BR-06: the room's maximum replaces the default, and the message states the real limit."""
    assert fran.patch(f'/rooms/{BOREAL}', json={'policies': {'maxDurationMinutes': 90}}).status_code == 200
    error = assert_error(ada.post('/bookings', json=booking(start='10:00', end='11:45')), 422, 'DURATION_TOO_LONG')
    assert '1h30' in error['message']
    assert ada.post('/bookings', json=booking(start='10:00', end='11:30')).status_code == 201
    error = assert_error(ada.post('/bookings', json=booking(roomId='R-KILN', attendeeCount=2, start='12:00', end='14:15', requestKey='K2')), 422, 'DURATION_TOO_LONG')
    assert '2 hours' in error['message']


# ---------- SRCH ----------
def test_srch07_find_a_time_lists_the_first_10_free_slots_across_days(fran):
    """SRCH-07: "list the first 10 free slots", also when one day alone cannot fill the list."""
    for n, (start, end) in enumerate((('07:00', '11:00'), ('11:00', '15:00'), ('15:00', '17:30'))):
        book(fran, f'full{n}', roomId='R-ATLAS', attendeeCount=2, start=start, end=end)
    slots = fran.get('/find-time', params={'roomIds': 'R-ATLAS', 'from': TUESDAY, 'to': WEDNESDAY, 'duration': 240}).json()['slots']
    # Tuesday has one 4-hour gap left (17:30-21:30); the other nine are Wednesday's earliest, a quarter hour apart.
    expected = [(TUESDAY, '17:30', '21:30')] + [(WEDNESDAY, f'{h:02d}:{m:02d}', f'{h + 4:02d}:{m:02d}')
                                               for h, m in ((7, 0), (7, 15), (7, 30), (7, 45), (8, 0), (8, 15), (8, 30), (8, 45), (9, 0))]
    assert [(s['date'], s['start'], s['end']) for s in slots] == expected


# ---------- REC, CLOS, BR-22 ----------
def test_rec02_skip_conflicts_also_when_the_first_date_is_the_taken_one(ada, bo):
    """REC-02: "skip conflicts (create the free ones and report the skipped dates)", whichever date is taken."""
    book(bo, 'taken', date=TUESDAY)
    response = ada.post('/series', json=booking(mode='skip_conflicts', recurrence={'frequency': 'weekly', 'weekdays': [1], 'count': 3}))
    assert response.status_code == 201, response.text
    assert [b['date'] for b in response.json()['bookings']] == ['2027-01-12', '2027-01-19']
    assert [(s['date'], s['code']) for s in response.json()['skipped']] == [(TUESDAY, 'BOOKING_CONFLICT')]


def test_clos01_a_partial_closure_needs_an_end_after_its_start(fran):
    """CLOS-01: a partial closure is a time range; one of no length closes nothing, so it is refused and not stored."""
    before = fran.get('/closures', params={'buildingId': 'B-HQ'}).json()
    for start, end in (('12:00', '12:00'), ('13:00', '12:00')):
        assert_error(fran.post('/buildings/B-HQ/closures', json={'name': 'Drill', 'date': TUESDAY, 'start': start, 'end': end}), 400, 'VALIDATION_ERROR')
    assert fran.get('/closures', params={'buildingId': 'B-HQ'}).json() == before


@pytest.mark.parametrize('later_slot_joins_first', [False, True])
def test_br22_people_waiting_for_different_slots_are_each_offered_their_own(client, ada, bo, cy, later_slot_joins_first):
    """BR-22: "When the slot frees, the first person in line is notified": back-to-back slots are two separate lines."""
    taken = book(ada, 'both', start='10:00', end='12:00')
    joining = [(bo, '10:00', '11:00'), (cy, '11:00', '12:00')]
    for user, start, end in reversed(joining) if later_slot_joins_first else joining:
        assert user.post('/waitlist', json={'roomId': BOREAL, 'date': TUESDAY, 'start': start, 'end': end}).status_code == 201
    ada.post(f"/bookings/{taken['id']}/cancel")
    assert [u.get('/me/waitlist').json()['entries'][0]['status'] for u in (bo, cy)] == ['offered', 'offered']
    assert [len(outbox(client, recipient=name, type='WAITLIST_OFFER')) for name in ('bo', 'cy')] == [1, 1]


# ---------- NOTIF ----------
def test_br22_notif06_view10_an_offer_reads_in_office_time_without_ids(client, ada, bo):
    """BR-22: 30 minutes to claim. VIEW-10: date-times people read are office time. NOTIF-06: no IDs in the text."""
    taken = book(ada, 'x')
    entry = bo.post('/waitlist', json={'roomId': BOREAL, 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    ada.post(f"/bookings/{taken['id']}/cancel")                     # at 08:00 office time, so the offer ends at 08:30
    note, = outbox(client, recipient='bo', type='WAITLIST_OFFER')
    assert 'Boreal' in note['body'] and '10:00-11:00' in note['body']
    assert '08:30' in note['body'] and '07:30' not in note['body'] and '+00:00' not in note['body']
    assert entry['id'] not in note['body']


def test_notif01_notif06_messages_name_the_room_people_know_not_its_id(client, ada, bo):
    """NOTIF-01: created, changed and cancelled notify organizer and attendees. NOTIF-06: "the body holds no ... IDs"."""
    created = book(ada, 'n', attendees=['U-BO'])
    assert ada.patch(f"/bookings/{created['id']}", json={'start': '14:00', 'end': '15:00'}).status_code == 200
    assert ada.post(f"/bookings/{created['id']}/cancel").status_code == 200
    for recipient in ('ada', 'bo'):
        notes = {n['type']: n for n in outbox(client, recipient=recipient)}
        assert set(notes) == {'BOOKING_CREATED', 'BOOKING_CHANGED', 'BOOKING_CANCELLED'}
        for note in notes.values():
            assert 'Boreal' in note['body'], note
            assert BOREAL not in note['body'] and created['id'] not in note['body'], note


def test_notif01_messages_from_the_system_name_the_room_too(client, ada, fran):
    """NOTIF-01: released and system-cancelled bookings notify the organizer. NOTIF-06: no IDs in the text."""
    ghost = book(ada, 'ghost', date=MONDAY, start='09:00', end='10:00')
    planned = book(ada, 'planned', start='12:00', end='13:00')
    set_clock(client, '2027-01-04T09:15')
    assert run_job(client, 'release-no-shows') == [ghost['id']]
    assert fran.post('/buildings/B-HQ/closures?confirm=true', json={'name': 'Move', 'date': TUESDAY}).json()['cancelledBookings'] == [planned['id']]
    for kind, about in (('BOOKING_RELEASED', ghost), ('BOOKING_CANCELLED', planned)):
        note, = outbox(client, recipient='ada', type=kind)
        assert note['bookingId'] == about['id']
        assert 'Boreal' in note['body'] and BOREAL not in note['body'] and about['id'] not in note['body']


@pytest.mark.parametrize('decision, kind, status', [('approve', 'BOOKING_APPROVED', 'active'), ('reject', 'BOOKING_REJECTED', 'rejected')])
def test_br18_notif01_the_organizer_hears_the_decision_and_the_reason(client, ada, fran, decision, kind, status):
    """BR-18: over 12 people waits for approval; "the organizer is notified", with the reason when rejected."""
    waiting = book(ada, 'big', roomId='R-EMBER', attendeeCount=14)
    assert waiting['status'] == 'pending'
    body = {'reason': 'Room reserved for training'} if decision == 'reject' else None
    assert fran.post(f"/bookings/{waiting['id']}/{decision}", json=body).json()['status'] == status
    note, = outbox(client, recipient='ada', type=kind)
    assert note['bookingId'] == waiting['id'] and ('Room reserved for training' in note['body']) == (decision == 'reject')


# ---------- AUTH, AUD ----------
def test_auth01_signing_out_ends_the_session_on_the_server(client):
    """AUTH-01: "sign out". A copy of the cookie made before signing out must be worthless afterwards."""
    csrf = client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'}).json()['csrfToken']
    copied = dict(client.cookies)
    assert client.post('/api/v1/auth/logout', headers={'X-CSRF-Token': csrf}).status_code == 200
    client.cookies.clear()
    client.cookies.update(copied)
    assert_error(client.get('/api/v1/auth/me'), 401, 'UNAUTHENTICATED')


def test_auth01_a_session_lasts_exactly_8_idle_hours(client):
    """AUTH-01: "A session lasts 8 hours of inactivity at most"."""
    def signed_in_at_eight():
        set_clock(client, '2027-01-04T08:00')
        assert client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'}).status_code == 200
    signed_in_at_eight()
    set_clock(client, '2027-01-04T16:00')
    assert client.get('/api/v1/auth/me').status_code == 200
    signed_in_at_eight()
    set_clock(client, '2027-01-04T16:01')
    assert_error(client.get('/api/v1/auth/me'), 401, 'UNAUTHENTICATED')


def test_auth06_a_booking_that_starts_this_minute_is_no_longer_a_future_booking(client, ada, fran):
    """AUTH-06: a deactivated user's "future bookings are cancelled"; the meeting starting now has begun."""
    now_starting = book(ada, 'now', date=MONDAY)
    later = book(ada, 'later', date=MONDAY, start='11:00', end='12:00')
    set_clock(client, '2027-01-04T10:00')
    assert fran.patch('/users/U-ADA', json={'active': False}).json()['cancelledBookings'] == [later['id']]
    assert status_of(fran, now_starting) == 'active'


def test_aud01_creating_and_revoking_an_api_token_is_in_the_audit_log_without_the_token(ada, fran):
    """AUD-01 (accounts), SEC-A09: who made a token, when and under what name is recorded; the secret is not."""
    made = ada.post('/me/tokens', json={'name': 'nightly script'}).json()
    ada.delete(f"/me/tokens/{made['id']}")
    entries = [e for e in fran.get('/audit', params={'entity': 'api_token'}).json()['entries'] if e['entityId'] == made['id']]
    assert sorted((e['action'], e['actor']) for e in entries) == [('TOKEN_CREATED', 'U-ADA'), ('TOKEN_REVOKED', 'U-ADA')]
    created = next(e for e in entries if e['action'] == 'TOKEN_CREATED')
    assert (created['after']['name'], created['after']['ownerId'], created['after']['role']) == ('nightly script', 'U-ADA', 'employee')
    assert made['token'] not in str(entries)


# ---------- API-04 ----------
def walk(user, path, key, **params):
    """Follow nextCursor to the end; a list that never ends fails instead of hanging."""
    seen, cursor = [], None
    for _ in range(50):
        response = user.get(path, params=params | {'limit': 2} | ({'cursor': cursor} if cursor else {}))
        assert response.status_code == 200, response.text
        assert len(response.json()[key]) <= 2
        seen += response.json()[key]
        cursor = response.json()['nextCursor']
        if cursor is None:
            return seen
    raise AssertionError(f'{path} never reached a last page')


def test_api04_every_paged_list_can_be_read_to_its_end_without_gaps_or_repeats(ada, fran):
    """API-04: "List endpoints are paginated with limit ... and an opaque cursor; responses include nextCursor"."""
    for n, start in enumerate(('09:00', '10:00', '11:00', '12:00', '13:00')):          # 5 bookings: 5 notifications, 5 audit entries
        book(fran, f'p{n}', start=start, end=f'{int(start[:2]) + 1}:00')
    asked = [ada.post('/support/requests', json={'topic': 'OTHER', 'subject': f'Question {n}', 'message': 'Hello', 'requestKey': f's{n}'}).json()['id']
             for n in range(5)]
    for user, path, key, at_least in ((fran, '/audit', 'entries', 10), (fran, '/me/notifications', 'notifications', 10), (fran, '/users', 'users', 5),
                                      (fran, '/bookings', 'bookings', 5), (fran, '/support/inbox', 'requests', 5), (ada, '/me/support-requests', 'requests', 5)):
        whole = user.get(path, params={'limit': 200}).json()[key]
        assert len(whole) >= at_least, path
        assert walk(user, path, key) == whole, path
    assert sorted(r['id'] for r in walk(ada, '/me/support-requests', 'requests')) == sorted(asked)


# ---------- SUP, RPT ----------
def test_sup05_the_number_of_hidden_closed_requests_follows_the_topic_filter(ada, fran):
    """SUP-05: closed requests are hidden unless asked, "as for removed bookings" (VIEW-03a: the note says how many)."""
    for n, topic in enumerate(('ROOM', 'ROOM', 'ACCOUNT')):
        made = ada.post('/support/requests', json={'topic': topic, 'subject': f'S{n}', 'message': 'Hello', 'requestKey': f's{n}'}).json()
        assert fran.post(f"/support/requests/{made['id']}/close").status_code == 200
    ada.post('/support/requests', json={'topic': 'ACCOUNT', 'subject': 'Still open', 'message': 'Hello', 'requestKey': 'open'})
    hidden = {t: fran.get('/support/inbox', params={'topic': t} if t else {}).json()['hiddenClosed'] for t in ('ROOM', 'ACCOUNT', 'BOOKING', None)}
    assert hidden == {'ROOM': 2, 'ACCOUNT': 1, 'BOOKING': 0, None: 3}


@pytest.mark.parametrize('kind', ['utilization', 'no-shows', 'right-sizing'])
def test_rpt_sec_api4_a_report_covers_at_most_366_days(fran, kind):
    """SEC-API4: "report <= 366 days"."""
    assert fran.get(f'/reports/{kind}', params={'from': '2027-01-01', 'to': '2028-01-02'}).status_code == 200      # 366 days later
    assert_error(fran.get(f'/reports/{kind}', params={'from': '2027-01-01', 'to': '2028-01-03'}), 400, 'VALIDATION_ERROR')


# ---------- the jobs on a real installation ----------
def test_chk02_no_shows_are_released_on_an_installation_nobody_configured(tmp_path, monkeypatch):
    """CHK-02: "released automatically". The jobs must run without anyone switching them on."""
    for name in ('RUN_SCHEDULER', 'ENABLE_TEST_API', 'APP_NOW', 'HOST'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('DATA_DIR', str(tmp_path / 'fresh'))
    monkeypatch.setenv('APP_NOW', '2027-01-04T08:00')
    monkeypatch.setenv('ENABLE_TEST_API', '1')
    monkeypatch.setenv('ALLOWED_HOSTS', 'testserver')
    from booking.db import Store
    installed = replace(load_settings(), scheduler_interval_seconds=0.05, log_requests=False)       # only the pace is changed
    Store(installed).reset()
    with TestClient(create_app(installed)) as client:
        ada = Api(client, client.post('/api/v1/test/session', json={'username': 'ada'}).json()['apiToken'])
        created = book(ada, 'ghost', date=MONDAY, start='09:00', end='10:00')
        set_clock(client, '2027-01-04T09:15')
        deadline = time.monotonic() + 10
        while status_of(ada, created) != 'released' and time.monotonic() < deadline:
            time.sleep(0.05)
        assert status_of(ada, created) == 'released'
