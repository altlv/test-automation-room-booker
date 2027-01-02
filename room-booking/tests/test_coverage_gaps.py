"""Tests added from the coverage report (scripts/coverage_report.py, 2026-12-22).

Each test exercises behaviour the report showed no test reached: a branch outcome never taken, a status change never
made. Each one checks a rule a user, an admin or an attacker would notice, not just that a line runs. Branches left
untested on purpose, and why, are listed in TEST-STRATEGY.md under "Coverage gaps: tested and accepted".
"""
import base64
from datetime import datetime, timezone

import pytest

from booking import api as api_module
from booking.db import Store
from booking.security import verify_password
from booking.timeutil import parse_time
from booking.errors import AppError
from .conftest import MONDAY, SATURDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox, run_job, set_clock

FRIDAY = '2027-01-08'
SUNDAY = '2027-01-10'


# ---------- bookings (BR, CHK) ----------
def test_br08_building_closed_on_a_weekday_by_its_opening_hours(ada, fran):
    hours = {d: ['07:00', '20:00'] for d in ('mon', 'tue', 'wed', 'thu')}  # Monday to Thursday only
    assert fran.patch('/buildings/B-HQ', json={'openingHours': hours}).status_code == 200
    error = assert_error(ada.post('/bookings', json=booking(date=FRIDAY)), 422, 'BUILDING_CLOSED')
    assert 'Fridays' in error['message']                                     # not the weekend message


def test_br13_a_checked_in_booking_cannot_be_changed(client, ada):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{created['id']}/check-in")
    assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'Renamed'}), 409, 'BOOKING_ALREADY_STARTED')


def test_br18_a_pending_booking_changed_so_it_needs_no_approval_becomes_active(ada):
    created = ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)).json()
    assert created['status'] == 'pending'
    changed = ada.patch(f"/bookings/{created['id']}", json={'attendeeCount': 4})
    assert changed.status_code == 200 and changed.json()['status'] == 'active'


def test_br12_repeating_a_cancel_is_still_limited_to_the_organizer(ada, bo):
    created = ada.post('/bookings', json=booking()).json()
    ada.post(f"/bookings/{created['id']}/cancel")
    assert_error(bo.post(f"/bookings/{created['id']}/cancel"), 403, 'FORBIDDEN')


def test_chk01_someone_unrelated_to_the_booking_cannot_check_in(client, ada, bo):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:00')
    assert_error(bo.post(f"/bookings/{created['id']}/check-in"), 403, 'FORBIDDEN')


def test_chk03_end_early_changes_nothing_in_the_last_slot(client, ada):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{created['id']}/check-in")
    set_clock(client, '2027-01-04T10:50')                                     # next 15-minute boundary is the end
    ended = ada.post(f"/bookings/{created['id']}/end").json()
    assert (ended['end'], ended['status']) == ('11:00', 'checked_in')


def test_api_bookings_list_filters_by_room_and_by_building(ada):
    boreal = ada.post('/bookings', json=booking()).json()
    fjord = ada.post('/bookings', json=booking(roomId='R-FJORD', requestKey='K2')).json()
    by_room = ada.get('/bookings', params={'roomId': 'R-BOREAL', 'mine': True}).json()['bookings']
    by_building = ada.get('/bookings', params={'buildingId': 'B-NORTH', 'mine': True}).json()['bookings']
    assert [b['id'] for b in by_room] == [boreal['id']]
    assert [b['id'] for b in by_building] == [fjord['id']]


# ---------- closures and maintenance (CLOS, ROOM-05) ----------
def test_clos03_a_closure_never_cancels_a_meeting_in_progress(client, ada, fran):
    running = ada.post('/bookings', json=booking(date=MONDAY)).json()
    later = ada.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='11:00', end='12:00',
                                               requestKey='K2')).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{running['id']}/check-in")
    result = fran.post('/buildings/B-HQ/closures?confirm=true',
                       json={'name': 'Power cut', 'date': MONDAY, 'start': '10:30', 'end': '12:00'}).json()
    assert result['cancelledBookings'] == [later['id']]
    assert ada.get(f"/bookings/{running['id']}").json()['status'] == 'checked_in'


def test_clos02_closures_list_for_all_buildings_and_by_date_range(fran):
    fran.post('/buildings/B-NORTH/closures', json={'name': 'Sauna day', 'date': WEDNESDAY})
    everything = fran.get('/closures').json()['closures']
    assert {'B-HQ', 'B-NORTH'} <= {c['buildingId'] for c in everything}
    in_range = fran.get('/closures', params={'from': WEDNESDAY, 'to': WEDNESDAY}).json()['closures']
    assert [c['name'] for c in in_range] == ['Sauna day']


def test_room05_maintenance_must_end_in_the_future(client, fran):
    set_clock(client, '2027-01-04T12:00')
    assert_error(fran.post('/rooms/R-BOREAL/maintenance', json={'date': MONDAY, 'start': '09:00', 'end': '10:00', 'reason': 'Too late'}),
                 400, 'VALIDATION_ERROR')


def test_room05_maintenance_never_cancels_a_started_booking_and_removing_it_twice_is_harmless(client, ada, fran):
    running = ada.post('/bookings', json=booking(date=MONDAY)).json()
    later = ada.post('/bookings', json=booking(date=MONDAY, start='11:00', end='12:00', requestKey='K2')).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{running['id']}/check-in")
    added = fran.post('/rooms/R-BOREAL/maintenance?cancelOverlapping=true',
                      json={'date': MONDAY, 'start': '10:00', 'end': '12:00', 'reason': 'Leak'}).json()
    assert added['cancelledBookings'] == [later['id']]
    assert ada.get(f"/bookings/{running['id']}").json()['status'] == 'checked_in'
    listed = fran.get('/rooms/R-BOREAL/maintenance').json()['maintenance']               # no date filter
    assert [m['id'] for m in listed] == [added['maintenance']['id']]
    block = added['maintenance']['id']
    assert fran.delete(f'/maintenance/{block}').status_code == 200
    again = fran.delete(f'/maintenance/{block}')
    assert again.status_code == 200 and again.json()['active'] is False


# ---------- reports (RPT) ----------
def test_rpt01_utilization_subtracts_closures_skips_weekends_and_counts_check_ins(client, ada, fran):
    fran.post('/buildings/B-HQ/closures', json={'name': 'Drill', 'date': TUESDAY, 'start': '09:00', 'end': '10:00'})
    fran.post('/buildings/B-HQ/closures', json={'name': 'Holiday', 'date': WEDNESDAY})
    created = ada.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{created['id']}/check-in")
    report = fran.get('/reports/utilization', params={'from': MONDAY, 'to': SUNDAY, 'roomId': 'R-ATLAS'}).json()
    [row] = report['rows']
    # 5 weekdays x 14.5 hours, minus the 1-hour drill, minus the whole-day holiday; the weekend adds nothing.
    assert row['openMinutes'] == 5 * 870 - 60 - 870
    assert (row['bookedMinutes'], row['checkedInMinutes']) == (60, 60)
    north = fran.get('/reports/utilization', params={'from': MONDAY, 'to': MONDAY, 'buildingId': 'B-NORTH'}).json()['rows']
    assert {r['buildingId'] for r in north} == {'B-NORTH'}


def test_rpt02_no_show_report_by_building_and_an_empty_csv(client, ada, fran):
    """E-19: a report without rows still has its header, and it is the header the report has with rows."""
    period = {'from': MONDAY, 'to': SUNDAY, 'buildingId': 'B-HQ'}
    report = fran.get('/reports/no-shows', params=period).json()
    assert (report['rooms'], report['organizers']) == ([], [])
    empty = fran.get('/reports/no-shows', params=period | {'format': 'csv'})
    assert empty.status_code == 200 and empty.text == 'id,name,released,checkedIn,noShowPercent,kind\n'
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{created['id']}/check-in")
    lines = fran.get('/reports/no-shows', params=period | {'format': 'csv'}).text.splitlines()
    assert lines[0] == empty.text.strip() and len(lines) == 3             # one room, one organizer


@pytest.mark.parametrize('kind, header', [
    ('utilization', 'roomId,roomName,buildingId,openMinutes,bookedMinutes,checkedInMinutes,bookedPercent,checkedInPercent'),
    ('right-sizing', 'roomId,roomName,capacity,bookings,undersizedBookings,undersizedPercent')])
def test_rpt04_a_csv_report_on_no_rooms_has_only_its_header(fran, kind, header):
    params = {'from': MONDAY, 'to': SUNDAY, 'format': 'csv'}
    assert fran.get(f'/reports/{kind}', params=params | {'buildingId': 'B-NONE'}).text == header + '\n'      # E-19
    assert fran.get(f'/reports/{kind}', params=params | {'buildingId': 'B-HQ'}).text.splitlines()[0] == header


def test_rpt01_unknown_report_format_is_rejected(fran):
    assert_error(fran.get('/reports/utilization', params={'from': MONDAY, 'to': MONDAY, 'format': 'xml'}), 400, 'VALIDATION_ERROR')


# ---------- search, suggestions, find time, schedule (SRCH, ROOM) ----------
def test_srch02_search_names_a_partial_closure_and_an_inactive_room(ada, fran):
    fran.post('/buildings/B-HQ/closures', json={'name': 'Drill', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'})
    during = ada.get('/rooms', params={'buildingId': 'B-HQ', 'date': TUESDAY, 'start': '10:30', 'end': '11:00'}).json()['rooms']
    assert {r['unavailableReason'] for r in during} == {'closure'}
    fran.post('/rooms/R-CEDAR/deactivate')
    after = {r['id']: r for r in fran.get('/rooms', params={'buildingId': 'B-HQ', 'date': TUESDAY, 'start': '12:00', 'end': '13:00',
                                                           'includeInactive': True}).json()['rooms']}
    assert after['R-CEDAR']['unavailableReason'] == 'inactive' and after['R-ATLAS']['available'] is True


def test_srch02_availability_needs_date_start_and_end_in_order(ada):
    assert_error(ada.get('/rooms', params={'date': TUESDAY}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/rooms', params={'date': TUESDAY, 'start': '11:00', 'end': '10:00'}), 400, 'VALIDATION_ERROR')


def test_srch04_no_suggestions_when_the_only_matching_room_is_blocked_all_day(ada, fran):
    fran.post('/rooms/R-MILL/maintenance', json={'date': TUESDAY, 'start': '07:00', 'end': '21:30', 'reason': 'Refit'})
    result = ada.get('/rooms', params={'buildingId': 'B-WEST', 'minCapacity': 10, 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    assert [r['available'] for r in result['rooms']] == [False] and result['suggestions'] == []


def test_srch04_no_suggestions_on_a_closed_day(ada):
    result = ada.get('/rooms', params={'buildingId': 'B-HQ', 'date': SATURDAY, 'start': '10:00', 'end': '11:00'}).json()
    assert {r['unavailableReason'] for r in result['rooms']} == {'closed-day'} and result['suggestions'] == []


def test_srch07_find_time_skips_rooms_whose_limit_is_shorter_than_the_meeting(ada):
    slots = ada.get('/find-time', params={'from': TUESDAY, 'to': TUESDAY, 'duration': 180, 'buildingId': 'B-WEST'}).json()['slots']
    assert slots and 'R-KILN' not in {s['roomId'] for s in slots}                # Kiln allows at most 2 hours


def test_view_schedule_has_no_free_time_after_a_booking_that_runs_to_closing(ada):
    ada.post('/bookings', json=booking(start='19:00', end='21:30'))
    free = ada.get('/rooms/R-BOREAL/schedule', params={'date': TUESDAY}).json()['free']
    assert free == [{'start': '07:00', 'end': '19:00'}]


def test_room06_changing_a_room_keeps_its_own_maximum_duration(fran):
    changed = fran.patch('/rooms/R-KILN', json={'capacity': 4}).json()
    assert (changed['capacity'], changed['policies']['maxDurationMinutes']) == (4, 120)


def test_room05_deactivation_moves_only_future_bookings_and_repeating_it_changes_nothing(client, ada, fran):
    started = ada.post('/bookings', json=booking(roomId='R-CEDAR', date=MONDAY)).json()
    future = ada.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K2')).json()
    set_clock(client, '2027-01-04T10:05')
    result = fran.post('/rooms/R-CEDAR/deactivate').json()
    assert (result['movedBookings'], result['cancelledBookings']) == ([future['id']], [])
    assert ada.get(f"/bookings/{started['id']}").json()['roomId'] == 'R-CEDAR'
    assert fran.post('/rooms/R-CEDAR/deactivate').json()['movedBookings'] == []


# ---------- users, sessions, tokens (AUTH, CAL-05) ----------
def test_auth01_login_needs_a_username_and_a_password(anon):
    assert_error(anon.post('/auth/login', json={'username': 'ada'}), 400, 'VALIDATION_ERROR')


def test_auth01_signing_out_without_a_session_is_harmless(anon):
    assert anon.post('/auth/logout').status_code in (200, 204)


def test_auth05_revoking_a_token_twice_is_harmless(ada):
    token = ada.post('/me/tokens', json={'name': 'ci'}).json()
    assert ada.delete(f"/me/tokens/{token['id']}").json()['revoked'] is True
    assert ada.delete(f"/me/tokens/{token['id']}").json()['revoked'] is True


def test_cal05_feed_address_stays_the_same_until_regenerated(ada):
    first = ada.get('/me/calendar-feed').json()['feedUrl']
    assert ada.get('/me/calendar-feed').json()['feedUrl'] == first
    assert ada.post('/me/calendar-feed').json()['feedUrl'] != first


def test_auth06_admin_cannot_demote_themself_but_can_change_another_users_role_and_name(fran):
    assert_error(fran.patch('/users/U-FRAN', json={'role': 'employee'}), 409, 'CANNOT_DEMOTE_SELF')
    assert_error(fran.patch('/users/U-BO', json={'role': 'boss'}), 400, 'VALIDATION_ERROR')
    assert_error(fran.patch('/users/U-BO', json={'displayName': ' '}), 400, 'VALIDATION_ERROR')
    changed = fran.patch('/users/U-BO', json={'role': 'assistant', 'displayName': 'Bo M.'}).json()
    assert (changed['role'], changed['displayName']) == ('assistant', 'Bo M.')


def test_auth03_delegates_must_be_other_active_users(fran):
    assert_error(fran.patch('/users/U-ADA', json={'delegates': ['U-ADA']}), 400, 'VALIDATION_ERROR')
    assert_error(fran.patch('/users/U-ADA', json={'delegates': ['U-NOBODY']}), 400, 'VALIDATION_ERROR')
    assert fran.patch('/users/U-ADA', json={'delegates': []}).status_code == 200


def test_auth06_password_set_by_an_admin_ends_the_users_sessions(client, fran):
    login = client.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-demo-pass'})
    assert login.status_code == 200
    bo_cookies = dict(client.cookies)
    client.cookies.clear()
    assert fran.patch('/users/U-BO', json={'password': 'bo-new-password-2027'}).status_code == 200
    client.cookies.clear()
    assert client.get('/api/v1/auth/me', cookies=bo_cookies).status_code == 401
    assert client.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-new-password-2027'}).status_code == 200


def test_auth06_deactivation_keeps_started_bookings_and_a_reactivated_user_can_sign_in(client, ada, bo, fran):
    started = bo.post('/bookings', json=booking(date=MONDAY)).json()
    future = bo.post('/bookings', json=booking(requestKey='K2')).json()
    set_clock(client, '2027-01-04T10:05')
    result = fran.patch('/users/U-BO', json={'active': False}).json()
    assert result['cancelledBookings'] == [future['id']]
    for colleague in (ada, fran):          # the meeting goes on, and everyone can still see whose it is
        seen = colleague.get(f"/bookings/{started['id']}").json()
        assert (seen['status'], seen['organizerId']) == ('active', 'U-BO')
    assert fran.patch('/users/U-BO', json={'active': True}).json()['active'] is True
    assert fran.patch('/users/U-BO', json={'active': True}).json()['cancelledBookings'] == []     # already active: no change
    client.cookies.clear()
    assert client.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-demo-pass'}).status_code == 200


# ---------- waitlist (BR-22) ----------
def test_br22_an_offer_is_made_only_when_the_whole_waitlisted_slot_is_free(client, ada, bo, cy):
    first = ada.post('/bookings', json=booking()).json()
    second = bo.post('/bookings', json=booking(start='11:00', end='12:00', requestKey='K2')).json()
    entry = cy.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '12:00'}).json()
    ada.post(f"/bookings/{first['id']}/cancel")
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'waiting'       # 11:00-12:00 is still taken
    bo.post(f"/bookings/{second['id']}/cancel")
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'offered'
    assert entry['id'] == cy.get('/me/waitlist').json()['entries'][0]['id']


def test_br22_waitlisted_times_must_be_on_15_minute_boundaries(ada):
    assert_error(ada.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:10', 'end': '11:00'}), 400, 'VALIDATION_ERROR')


def test_br22_an_offer_cannot_be_claimed_twice_or_after_its_30_minutes(client, ada, bo, cy):
    taken = ada.post('/bookings', json=booking()).json()
    entry = bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    ada.post(f"/bookings/{taken['id']}/cancel")
    assert bo.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Mine', 'attendeeCount': 2, 'requestKey': 'c1'}).status_code == 201
    assert_error(bo.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Mine', 'attendeeCount': 2, 'requestKey': 'c2'}),
                 409, 'OFFER_ALREADY_CLAIMED')
    other = ada.post('/bookings', json=booking(start='14:00', end='15:00', requestKey='K3')).json()
    late = cy.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '14:00', 'end': '15:00'}).json()
    ada.post(f"/bookings/{other['id']}/cancel")
    set_clock(client, '2027-01-04T08:31')                         # past the offer, before the expiry job has run
    assert_error(cy.post(f"/waitlist/{late['id']}/claim", json={'title': 'Too late', 'attendeeCount': 2, 'requestKey': 'c3'}),
                 409, 'OFFER_EXPIRED')


# ---------- recurring series (REC) ----------
SERIES = {'roomId': 'R-ATLAS', 'title': 'Stand-up', 'attendeeCount': 3, 'date': '2027-01-11', 'start': '10:00', 'end': '11:00',
          'requestKey': 'S1', 'recurrence': {'frequency': 'weekly', 'weekdays': [0, 2], 'count': 4}}


def test_rec01_until_must_not_be_before_the_first_date_and_a_series_has_at_most_52_occurrences(ada):
    assert_error(ada.post('/series', json=SERIES | {'recurrence': {'frequency': 'daily', 'until': '2027-01-08'}}), 400, 'VALIDATION_ERROR')
    every_day = {'frequency': 'weekly', 'weekdays': [0, 1, 2, 3, 4, 5, 6], 'until': '2027-03-04'}
    assert_error(ada.post('/series', json=SERIES | {'recurrence': every_day}), 400, 'VALIDATION_ERROR')
    by_until = ada.post('/series', json=SERIES | {'recurrence': {'frequency': 'daily', 'until': '2027-01-15'}})
    assert by_until.status_code == 201 and len(by_until.json()['bookings']) == 5


def test_rec01_a_request_key_cannot_be_reused_for_a_different_series(ada):
    assert ada.post('/series', json=SERIES).status_code == 201
    assert_error(ada.post('/series', json=SERIES | {'title': 'Other'}), 409, 'IDEMPOTENCY_KEY_REUSED')


def test_rec01_a_series_that_is_wrong_in_itself_is_refused_as_a_whole_not_date_by_date(ada):
    error = assert_error(ada.post('/series', json=SERIES | {'attendeeCount': 0}), 400, 'VALIDATION_ERROR')
    assert 'attendeeCount' in error['message']                                # what is wrong, not "3 of 3 dates cannot be booked"
    assert_error(ada.post('/series', json=SERIES | {'organizerId': 'U-BO'}), 403, 'FORBIDDEN')
    assert ada.get('/bookings', params={'mine': 'true', 'from': '2027-01-01', 'to': '2027-03-01'}).json()['bookings'] == []


def test_rec03_only_the_organizer_changes_a_series_and_dates_stay_fixed(ada, bo):
    created = ada.post('/series', json=SERIES).json()
    sid, first = created['series']['id'], created['bookings'][0]['id']
    assert_error(bo.patch(f'/series/{sid}', json={'title': 'Mine now'}), 403, 'FORBIDDEN')
    assert_error(ada.patch(f'/series/{sid}', json={'date': '2027-01-12'}), 400, 'VALIDATION_ERROR')
    assert_error(ada.patch(f'/series/{sid}', json={}), 400, 'VALIDATION_ERROR')
    other = ada.post('/series', json=SERIES | {'requestKey': 'S2', 'start': '12:00', 'end': '13:00'}).json()
    assert_error(ada.patch(f'/series/{sid}', params={'scope': 'following', 'fromBookingId': other['bookings'][0]['id']},
                           json={'title': 'Moved'}), 400, 'VALIDATION_ERROR')
    assert ada.patch(f'/series/{sid}', params={'scope': 'following', 'fromBookingId': first}, json={'title': 'Renamed'}).status_code == 200


# ---------- small rules ----------
def test_notif_marking_a_notification_read_twice_is_harmless(client, ada, bo):
    created = ada.post('/bookings', json=booking(attendees=['U-BO'])).json()
    ada.post(f"/bookings/{created['id']}/cancel")
    [note] = bo.get('/me/notifications').json()['notifications'][:1]
    first = bo.post(f"/me/notifications/{note['id']}/read").json()
    again = bo.post(f"/me/notifications/{note['id']}/read").json()
    assert first['readAt'] and again['readAt'] == first['readAt']


def test_api_paging_rejects_a_negative_cursor_and_a_limit_out_of_range(aud):
    negative = base64.urlsafe_b64encode(b'o:-5').decode()
    assert_error(aud.get('/audit', params={'cursor': negative}), 400, 'VALIDATION_ERROR')
    assert_error(aud.get('/audit', params={'limit': 0}), 400, 'VALIDATION_ERROR')


def test_aud01_audit_range_must_not_end_before_it_starts(aud):
    assert_error(aud.get('/audit', params={'from': TUESDAY, 'to': MONDAY}), 400, 'VALIDATION_ERROR')


def test_sup03_reopening_a_request_that_is_not_closed_changes_nothing(ada, fran):
    created = ada.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Cold', 'message': 'Ember is cold',
                                                       'requestKey': 'sup-1'}).json()
    reopened = fran.post(f"/support/requests/{created['id']}/reopen")
    assert reopened.status_code == 200 and reopened.json()['status'] == created['status'] == 'open'


def test_sec_rate_limit_window_clears_after_a_minute(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(api_module.time, 'monotonic', lambda: now[0])
    limiter = api_module.RateLimiter(2)
    limiter.check('ip')
    limiter.check('ip')
    with pytest.raises(AppError) as blocked:
        limiter.check('ip')
    assert blocked.value.status == 429
    now[0] += 60                                                  # the oldest hits leave the one-minute window
    limiter.check('ip')


def test_sec_a02_a_hash_from_another_algorithm_never_verifies():
    assert verify_password('secret', 'md5$1$salt$abc') is False


@pytest.mark.parametrize('value,ok', [('24:00', True), ('24:15', False), ('25:00', False), ('23:60', False)])
def test_br07_times_of_day_stop_at_24_00(value, ok):
    if ok:
        assert parse_time(value, 'end') == 24 * 60
    else:
        with pytest.raises(AppError):
            parse_time(value, 'end')


def test_test02_reset_refuses_a_database_this_app_did_not_create(settings):
    (settings.data_dir / '.fixture-owner').unlink()
    with pytest.raises(RuntimeError, match='unmarked'):
        Store(settings).reset()


# ---------- the background scheduler (CHK-02, BR-18, BR-22 jobs without the test endpoint) ----------
def test_chk02_the_background_scheduler_releases_a_no_show_on_its_own(client, ada, settings):
    # Every other job test runs the jobs through /test/jobs; this one starts the real scheduler thread.
    import dataclasses
    import time
    from booking.jobs import Scheduler
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:15')
    scheduler = Scheduler(Store(settings), dataclasses.replace(settings, scheduler_interval_seconds=0.05))
    scheduler.start()
    scheduler.start()                                             # a second start does not add a second thread
    try:
        for _ in range(100):
            if ada.get(f"/bookings/{created['id']}").json()['status'] == 'released':
                break
            time.sleep(0.05)
    finally:
        scheduler.stop()
        scheduler.thread.join(timeout=5)
    assert ada.get(f"/bookings/{created['id']}").json()['cancelReason'] == 'NO_SHOW'


# ---------- requirements no test cited (2026-12-22) ----------
def test_br03_the_organizer_name_is_the_display_name_required_trimmed_at_most_40(as_user, fran):
    # Since v3 the alias is the user's display name (BR-14), so BR-03 is enforced where an admin sets that name.
    new = {'username': 'dee', 'password': 'dee-demo-pass'}
    for bad in ('   ', 'x' * 41):
        assert_error(fran.post('/users', json=new | {'displayName': bad}), 400, 'VALIDATION_ERROR')
    assert fran.post('/users', json=new | {'displayName': f"  {'D' * 40}  "}).status_code == 201
    assert as_user('dee').post('/bookings', json=booking()).json()['organizerAlias'] == 'D' * 40


def test_cal06_an_invited_person_sees_every_change_to_a_private_booking_in_order(ada, bo):
    created = ada.post('/bookings', json=booking(private=True, attendees=['U-BO'])).json()
    ada.patch(f"/bookings/{created['id']}", json={'start': '14:00', 'end': '15:00'})
    ada.post(f"/bookings/{created['id']}/cancel", json={'reason': 'Moved online'})
    entries = bo.get(f"/bookings/{created['id']}/history").json()['entries']
    assert [(e['action'], e['actor']) for e in entries] == [(f'BOOKING_{a}', 'U-ADA') for a in ('CREATED', 'UPDATED', 'CANCELLED')]
    assert (entries[1]['before']['start'], entries[1]['after']['start']) == ('10:00', '14:00')


def test_notif05_a_notification_says_what_happened_to_which_booking_for_whom_and_when(client, ada):
    created = ada.post('/bookings', json=booking(attendees=['U-BO'])).json()
    sent = outbox(client, recipient='bo', type='BOOKING_CREATED')
    assert len(sent) == 1
    assert (sent[0]['recipientId'], sent[0]['bookingId'], sent[0]['createdAt']) == ('U-BO', created['id'], '2027-01-04T07:00:00+00:00')
    assert 'Planning' in sent[0]['subject'] + sent[0]['body'] and 'Boreal' in sent[0]['subject'] + sent[0]['body']


def test_test06_a_test_session_works_as_a_cookie_and_as_a_token_for_that_user_only(client):
    token = client.post('/api/v1/test/session', json={'username': 'bo'}).json()['apiToken']
    assert client.get('/api/v1/auth/me').json()['user']['username'] == 'bo'              # the cookie alone
    client.cookies.clear()
    assert client.get('/api/v1/auth/me').status_code == 401
    by_token = client.get('/api/v1/auth/me', headers={'Authorization': f'Bearer {token}'}).json()
    assert by_token['user']['username'] == 'bo'
    assert_error(client.post('/api/v1/test/session', json={'username': 'nobody'}), 404, 'USER_NOT_FOUND')


def test_clos03_a_meeting_checked_in_early_is_kept_although_it_has_not_started(client, ada, fran):
    early = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T09:55')                                     # check-in is open, the meeting starts at 10:00
    assert ada.post(f"/bookings/{early['id']}/check-in").status_code == 200
    result = fran.post('/buildings/B-HQ/closures?confirm=true', json={'name': 'Power cut', 'date': MONDAY}).json()
    assert result['cancelledBookings'] == []
    assert ada.get(f"/bookings/{early['id']}").json()['status'] == 'checked_in'


def test_rec01_a_series_may_run_up_to_the_last_bookable_day_but_not_past_it(ada):
    # 60 days after Monday 4 January is Friday 5 March.
    fridays = {'roomId': 'R-ATLAS', 'title': 'Demo', 'attendeeCount': 2, 'date': '2027-01-22', 'start': '10:00', 'end': '11:00', 'requestKey': 'F1'}
    rule = {'frequency': 'weekly', 'weekdays': [4]}
    assert_error(ada.post('/series', json=fridays | {'recurrence': rule | {'until': '2027-03-06'}}), 422, 'SERIES_BEYOND_HORIZON')
    created = ada.post('/series', json=fridays | {'recurrence': rule | {'until': '2027-03-05'}})
    assert created.status_code == 201, created.text
    assert [b['date'] for b in created.json()['bookings']][-1] == '2027-03-05'
