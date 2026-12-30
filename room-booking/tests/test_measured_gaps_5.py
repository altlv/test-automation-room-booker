"""Rules that a fifth random sample of small bugs (seed 5, 2026-12-30) showed nobody checked on the server. Expected values
come from REQUIREMENTS.md; the name says which rule."""
import pytest

from .conftest import MONDAY, TUESDAY, assert_error, booking, run_job, set_clock
from .test_measured_gaps_3 import logged, ok


def sign_in(client, username):
    ok(client.post('/api/v1/auth/login', json={'username': username, 'password': f'{username}-demo-pass'}))
    return dict(client.cookies)


def with_cookies(client, cookies):
    client.cookies.clear()
    client.cookies.update(cookies)
    status = client.get('/api/v1/auth/me').status_code
    client.cookies.clear()
    return status


# ---------- access and privacy ----------
def test_auth07_a_sign_in_from_before_leaving_does_not_work_again_after_coming_back(client, fran):
    cookies = sign_in(client, 'bo')
    assert with_cookies(client, cookies) == 200
    ok(fran.patch('/users/U-BO', json={'active': False}))
    assert with_cookies(client, cookies) == 401
    ok(fran.patch('/users/U-BO', json={'active': True}))
    assert with_cookies(client, cookies) == 401


def test_br24_my_bookings_lists_what_somebody_is_invited_to_and_nothing_of_others(ada, bo):
    ok(ada.post('/bookings', json=booking(title='With Cy', attendees=['U-CY'])))
    invited = ok(ada.post('/bookings', json=booking(title='With Bo', roomId='R-CEDAR', requestKey='K2', attendees=['U-BO'])))
    mine = ok(bo.get('/bookings', params={'mine': 'true'}))
    assert [b['id'] for b in mine['bookings']] == [invited['id']]
    assert mine['total'] == 1


def test_auth01_the_clean_up_removes_sessions_idle_for_more_than_eight_hours_and_keeps_the_others(client):
    set_clock(client, f'{MONDAY}T08:00')
    old = sign_in(client, 'ada')
    client.cookies.clear()
    set_clock(client, f'{MONDAY}T15:00')
    recent = sign_in(client, 'bo')
    client.cookies.clear()
    set_clock(client, f'{MONDAY}T16:30')
    assert len(run_job(client, 'purge-sessions')) == 1
    assert [with_cookies(client, c) for c in (old, recent)] == [401, 200]


# ---------- the audit log (AUD-01) ----------
def test_aud01_a_new_account_is_logged_with_who_made_it_and_its_role_but_never_the_password(fran):
    made = ok(fran.post('/users', json={'username': 'dee', 'displayName': 'Dee Novak', 'role': 'assistant', 'password': 'first-pass-123'}))
    [line] = logged(fran, 'USER_CREATED')
    assert (line['actor'], line['entity'], line['entityId'], line['before']) == ('U-FRAN', 'user', made['id'], None)
    assert (line['after']['displayName'], line['after']['role']) == ('Dee Novak', 'assistant')
    assert 'first-pass-123' not in fran.get('/audit').text


def test_aud01_a_new_floor_is_logged_with_its_building_number_and_name(fran):
    ok(fran.post('/buildings/B-HQ/floors', json={'id': 5, 'name': 'Library'}))
    [line] = logged(fran, 'FLOOR_CREATED')
    assert (line['actor'], line['entity'], line['entityId'], line['before']) == ('U-FRAN', 'floor', 'B-HQ/5', None)
    assert (line['after']['buildingId'], line['after']['id'], line['after']['name']) == ('B-HQ', 5, 'Library')


def test_aud01_a_new_calendar_link_is_logged_without_the_link(ada, fran):
    link = ok(ada.post('/me/calendar-feed'))['feedUrl']
    [line] = logged(fran, 'FEED_TOKEN_REGENERATED')
    assert (line['actor'], line['entity'], line['entityId']) == ('U-ADA', 'user', 'U-ADA')
    assert link.removeprefix('/calendar/').removesuffix('.ics') not in fran.get('/audit').text


# ---------- lists and reports ----------
def test_rpt02_the_no_show_report_of_a_building_counts_that_building_and_those_dates_only(client, ada, bo, fran):
    for who, room, day, now in ((ada, 'R-BOREAL', MONDAY, '11:00'), (bo, 'R-FJORD', MONDAY, '10:00'), (bo, 'R-CEDAR', TUESDAY, '11:00')):
        # the clock is Berlin's; Fjord is in Helsinki, an hour ahead
        held = ok(who.post('/bookings', json=booking(roomId=room, date=day, start='11:00', end='12:00', attendeeCount=2, requestKey=room)))
        set_clock(client, f'{day}T{now}')
        ok(who.post(f"/bookings/{held['id']}/check-in"))
        set_clock(client, f'{MONDAY}T08:00')
    report = ok(fran.get('/reports/no-shows', params={'from': MONDAY, 'to': MONDAY, 'buildingId': 'B-HQ'}))
    assert [(r['id'], r['checkedIn']) for r in report['rooms']] == [('R-BOREAL', 1)]
    assert [(o['id'], o['checkedIn']) for o in report['organizers']] == [('U-ADA', 1)]


def test_room09_every_floor_is_listed_once_with_its_own_building(ada):
    floors = ok(ada.get('/floors'))['floors']
    assert sorted((f['buildingName'], f['id'], f['name']) for f in floors) == [
        ('Harbour HQ', 1, 'Quayside'), ('Harbour HQ', 2, 'Workshops'), ('Harbour HQ', 3, 'Events'), ('Harbour HQ', 4, 'Roof terrace'),
        ('North Office', 1, 'Reception'), ('North Office', 4, 'Boardroom'), ('West Lab', 0, 'Ground floor'), ('West Lab', 1, 'Lab')]


def test_auth06_the_user_list_still_shows_who_left_and_that_they_did(fran):
    ok(fran.patch('/users/U-BO', json={'active': False}))
    assert [(u['username'], u['active']) for u in ok(fran.get('/users'))['users']] == [
        ('ada', True), ('aud', True), ('bo', False), ('cy', True), ('fran', True)]


# ---------- refusals ----------
@pytest.mark.parametrize('path, body', [('messages', {'message': 'More', 'status': 'closed'}), ('close', {'resolution': 'Fixed', 'closedBy': 'U-BO'})])
def test_sup09_an_unknown_field_is_refused_and_the_request_stays_as_it_was(ada, path, body):
    made = ok(ada.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Projector', 'message': 'It flickers', 'requestKey': 'S1'}))
    url = f"/support/requests/{made['id']}"
    before = ok(ada.get(url))
    assert_error(ada.post(f'{url}/{path}', json=body), 400, 'UNKNOWN_FIELD')
    assert ok(ada.get(url)) == before


@pytest.mark.parametrize('last, status', [('2027-03-17', 201), ('2027-03-18', 400)])
def test_rec01_a_series_until_a_date_may_have_52_dates_but_not_53(fran, last, status):
    """52 weekdays from Tuesday 5 January end on Wednesday 17 March."""
    ok(fran.patch('/settings', json={'horizonDays': 90}))
    answer = fran.post('/series', json=booking(requestKey='S') | {'recurrence': {'frequency': 'daily', 'until': last}, 'mode': 'all_or_nothing'})
    assert answer.status_code == status, answer.text
    if status == 201:
        assert (len(answer.json()['bookings']), answer.json()['bookings'][-1]['date']) == (52, last)


def test_br15_the_refusal_says_how_much_is_booked_that_day_and_what_the_limit_is(ada):
    ok(ada.post('/bookings', json=booking(start='07:00', end='20:00')))
    error = assert_error(ada.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K2', start='10:00', end='12:00')), 422, 'DAILY_QUOTA_EXCEEDED')
    assert f'13h00 booked on {TUESDAY}' in error['message'] and '14h30' in error['message']
