"""Audit AUD, reports RPT, calendar CAL-05/06, API-01..08, TEST-01..09, NFR-06/14/17."""
import csv
import io
import sqlite3

from fastapi.testclient import TestClient
import pytest

from booking.api import create_app
from .conftest import MONDAY, TUESDAY, assert_error, booking, set_clock


# ---------- AUD ----------
def test_aud01_changes_are_audited_with_before_and_after(ada, fran):
    created = ada.post('/bookings', json=booking()).json()
    ada.patch(f"/bookings/{created['id']}", json={'title': 'Renamed'})
    entries = fran.get('/audit', params={'entity': 'booking', 'entityId': created['id']}).json()['entries']
    assert [e['action'] for e in entries] == ['BOOKING_CREATED', 'BOOKING_UPDATED']
    assert entries[1]['actor'] == 'U-ADA' and entries[1]['before']['title'] == 'Planning' and entries[1]['after']['title'] == 'Renamed'
    assert ada.get(f"/bookings/{created['id']}/history").json()['entries'] == entries


def test_aud04_rejections_are_not_audited_but_login_failures_are(client, ada, fran):
    before = fran.get('/audit').json()['total']
    ada.post('/bookings', json=booking(attendeeCount=99))
    assert fran.get('/audit').json()['total'] == before
    client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'wrong-password'})
    failures = fran.get('/audit', params={'action': 'LOGIN_FAILED'}).json()['entries']
    assert len(failures) == 1 and failures[0]['actor'] == 'anonymous' and failures[0]['entityId'] == 'ada'


def test_aud02_no_api_can_change_audit(fran):
    for method in ('post', 'put', 'patch', 'delete'):
        assert getattr(fran, method)('/audit').status_code == 405


def test_aud03_filters_and_csv(ada, fran):
    ada.post('/bookings', json=booking())
    response = fran.get('/audit', params={'actor': 'U-ADA', 'format': 'csv'})
    assert response.headers['content-type'].startswith('text/csv')
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [r['action'] for r in rows] == ['TEST_SESSION', 'BOOKING_CREATED']
    assert fran.get('/audit', params={'from': '2027-01-04', 'to': '2027-01-04'}).json()['total'] >= 2
    assert fran.get('/audit', params={'from': '2027-01-05'}).json()['total'] == 0
    assert_error(fran.get('/audit', params={'format': 'xml'}), 400, 'VALIDATION_ERROR')


# ---------- RPT ----------
def test_rpt01_utilization_example_from_the_spec(client, fran):
    # Atlas is open 14.5 hours a day. 7.25 booked hours on Monday, none on Tuesday -> 25.0 %.
    fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='09:00', end='12:00', requestKey='a'))
    fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='13:00', end='17:15', requestKey='b'))
    cancelled = fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='17:15', end='19:00', requestKey='c')).json()
    fran.post(f"/bookings/{cancelled['id']}/cancel")
    rows = {r['roomId']: r for r in fran.get('/reports/utilization', params={'from': MONDAY, 'to': TUESDAY}).json()['rows']}
    assert (rows['R-ATLAS']['openMinutes'], rows['R-ATLAS']['bookedMinutes'], rows['R-ATLAS']['bookedPercent']) == (1740, 435, 25.0)
    assert rows['R-CEDAR']['bookedPercent'] == 0.0


def test_rpt01_released_time_counts_until_release(client, fran):
    created = fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='09:00', end='11:00')).json()
    set_clock(client, '2027-01-04T09:15')
    client.post('/api/v1/test/jobs/release-no-shows/run')
    assert fran.get(f"/bookings/{created['id']}").json()['status'] == 'released'
    row = fran.get('/reports/utilization', params={'from': MONDAY, 'to': MONDAY, 'roomId': 'R-ATLAS'}).json()['rows'][0]
    assert row['bookedMinutes'] == 15


def test_rpt02_rpt03_rpt04_no_shows_right_sizing_csv(client, fran):
    a = fran.post('/bookings', json=booking(roomId='R-CEDAR', attendeeCount=2, date=MONDAY, start='09:00', end='10:00', requestKey='a')).json()
    fran.post('/bookings', json=booking(roomId='R-CEDAR', attendeeCount=10, date=MONDAY, start='10:00', end='11:00', requestKey='b'))
    set_clock(client, '2027-01-04T09:05')
    fran.post(f"/bookings/{a['id']}/check-in")
    set_clock(client, '2027-01-04T10:20')
    client.post('/api/v1/test/jobs/release-no-shows/run')
    shows = fran.get('/reports/no-shows', params={'from': MONDAY, 'to': MONDAY}).json()
    assert shows['rooms'] == [{'id': 'R-CEDAR', 'name': 'Cedar', 'released': 1, 'checkedIn': 1, 'noShowPercent': 50.0}]
    sizing = {r['roomId']: r for r in fran.get('/reports/right-sizing', params={'from': MONDAY, 'to': MONDAY}).json()['rows']}
    assert (sizing['R-CEDAR']['bookings'], sizing['R-CEDAR']['undersizedBookings'], sizing['R-CEDAR']['undersizedPercent']) == (2, 1, 50.0)
    text = fran.get('/reports/right-sizing', params={'from': MONDAY, 'to': MONDAY, 'format': 'csv'}).text
    csv_rows = {r['roomId']: r for r in csv.DictReader(io.StringIO(text))}
    assert csv_rows['R-CEDAR']['undersizedPercent'] == '50.0' and csv_rows['R-ATLAS']['undersizedPercent'] == ''
    assert_error(fran.get('/reports/utilization', params={'from': TUESDAY, 'to': MONDAY}), 400, 'VALIDATION_ERROR')
    assert_error(fran.get('/reports/utilization', params={'from': '2027-01-01', 'to': '2028-02-01'}), 400, 'VALIDATION_ERROR')


# ---------- CAL-05 ----------
def test_cal05_ics_download_and_private_feed(client, ada, bo):
    created = ada.post('/bookings', json=booking(attendees=['U-BO'])).json()
    ics = ada.get(f"/bookings/{created['id']}/calendar.ics")
    assert ics.headers['content-type'].startswith('text/calendar')
    assert 'DTSTART;TZID=Europe/Berlin:20270105T100000' in ics.text and 'SUMMARY:Planning' in ics.text
    feed = bo.get('/me/calendar-feed').json()['feedUrl']
    assert feed.startswith('/calendar/feed_')
    assert f"UID:{created['id']}" in client.get(feed).text
    new_feed = bo.post('/me/calendar-feed').json()['feedUrl']
    assert new_feed != feed and client.get(feed).status_code == 404 and client.get(new_feed).status_code == 200


# ---------- API ----------
def test_api03_versioned_paths_and_aliases(ada):
    assert ada.get('/api/v1/rooms').status_code == 200
    assert ada.client.get('/rooms', headers=ada.headers).status_code == 200
    schema = ada.get('/openapi.json').json()
    assert '/api/v1/bookings' in schema['paths'] and '/bookings' not in schema['paths']


def test_api05_request_id_echoed_and_in_errors(ada):
    response = ada.get('/bookings/BK-missing', headers={'X-Request-Id': 'trace-123'})
    assert response.headers['X-Request-Id'] == 'trace-123' and response.json()['error']['requestId'] == 'trace-123'
    generated = ada.get('/health', headers={'X-Request-Id': 'bad id with spaces'}).headers['X-Request-Id']
    assert len(generated) == 32


def test_api06_rate_limit_without_test_api(settings):
    settings.enable_test_api = False
    settings.rate_limit_per_minute = 5
    with TestClient(create_app(settings)) as c:
        token = c.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-demo-pass'})
        assert token.status_code == 200
        headers = {'X-CSRF-Token': token.json()['csrfToken']}
        codes = [c.get('/api/v1/rooms', headers=headers).status_code for _ in range(6)]
        assert codes == [200] * 5 + [429]
        limited = c.get('/api/v1/rooms')
        assert limited.headers['Retry-After'] and limited.json()['error']['code'] == 'RATE_LIMITED'
        assert c.get('/api/v1/health').status_code == 200        # unauthenticated endpoints are not limited


def test_nfr06_security_headers(anon):
    response = anon.get('/')
    csp = response.headers['Content-Security-Policy']
    assert "script-src 'self'" in csp and "style-src 'self'" in csp
    assert 'unsafe-inline' not in csp and 'unsafe-eval' not in csp          # E-23, found by the ZAP scan
    assert response.headers['X-Content-Type-Options'] == 'nosniff' and response.headers['Referrer-Policy'] == 'same-origin'
    assert anon.get('/docs').status_code == 200


def test_nfr14_metrics_and_health(ada, anon):
    ada.get('/rooms')
    text = anon.get('/metrics').text
    assert 'http_requests_total{method="GET",route="/rooms",status="200"} 1' in text      # route label is version-agnostic
    assert 'http_request_duration_seconds_count{method="GET",route="/rooms"} 1' in text
    assert anon.get('/health').json()['database'] == 'ok'


def test_nfr17_storage_failure_returns_503_and_process_recovers(settings, ada, monkeypatch):
    from booking import db
    original = db.Store.connect

    def broken(self):
        raise db.StorageUnavailable('disk unplugged')
    monkeypatch.setattr(db.Store, 'connect', broken)
    assert_error(ada.post('/bookings', json=booking()), 503, 'STORAGE_UNAVAILABLE')
    assert ada.get('/health').status_code == 503
    monkeypatch.setattr(db.Store, 'connect', original)
    assert ada.post('/bookings', json=booking()).status_code == 201


def test_nfr17_sqlite_error_mid_transaction_rolls_back(settings, ada, monkeypatch):
    from booking import bookings as module
    def explode(*args, **kwargs):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(module.audit, 'record', explode)
    assert_error(ada.post('/bookings', json=booking()), 503, 'STORAGE_UNAVAILABLE')
    monkeypatch.undo()
    assert ada.get('/bookings').json()['bookings'] == []


def test_unknown_route_json(anon):
    assert_error(anon.get('/nope'), 404, 'NOT_FOUND')


# ---------- TEST ----------
def test_test01_clock_set_advance_unfreeze(client):
    assert client.post('/api/v1/test/clock', json={'now': '2027-01-05T09:45'}).json() == {'now': '2027-01-05T08:45+00:00', 'frozen': True}
    assert client.post('/api/v1/test/clock', json={'advanceMinutes': 30}).json()['now'] == '2027-01-05T09:15+00:00'
    assert client.post('/api/v1/test/clock', json={'frozen': False}).json()['frozen'] is False
    assert_error(client.post('/api/v1/test/clock', json={}), 400, 'VALIDATION_ERROR')


@pytest.mark.parametrize('profile,minimum', [('empty', 0), ('demo', 9), ('busy-week', 150), ('edge-cases', 10)])
def test_test02_seed_profiles(client, fran, profile, minimum):
    assert client.post(f'/api/v1/test/reset?profile={profile}').json()['profile'] == profile
    assert client.get('/api/v1/bookings', headers=fran.headers).status_code == 401      # reset wipes tokens
    token = client.post('/api/v1/test/session', json={'username': 'fran'}).json()['apiToken']
    client.cookies.clear()
    count = client.get('/api/v1/bookings', params={'limit': 1}, headers={'Authorization': f'Bearer {token}'}).json()['total']
    assert count == 0 if profile == 'empty' else count >= minimum
    assert_error(client.post('/api/v1/test/reset?profile=nope'), 400, 'UNKNOWN_PROFILE')


def test_test03_unknown_job(client):
    assert_error(client.post('/api/v1/test/jobs/nope/run'), 404, 'JOB_NOT_FOUND')


def test_test05_outbox_filter_and_clear(client, ada):
    ada.post('/bookings', json=booking(attendees=['U-BO']))
    assert len(client.get('/api/v1/test/outbox', params={'recipient': 'bo'}).json()['notifications']) == 1
    client.delete('/api/v1/test/outbox')
    assert client.get('/api/v1/test/outbox').json()['notifications'] == []


def test_test07_test_api_absent_by_default_and_refused_off_loopback(settings):
    settings.enable_test_api = False
    with TestClient(create_app(settings)) as c:
        assert c.post('/api/v1/test/reset').status_code == 404
        assert c.post('/api/v1/test/session', json={'username': 'ada'}).status_code == 404
    settings.enable_test_api, settings.host = True, '0.0.0.0'
    with pytest.raises(RuntimeError):
        create_app(settings)


def test_test09_deterministic_ids(settings):
    settings.deterministic_ids = True
    from booking.db import Store
    Store(settings).reset()
    with TestClient(create_app(settings)) as c:
        token = c.post('/api/v1/test/session', json={'username': 'fran'}).json()['apiToken']
        c.cookies.clear()
        h = {'Authorization': f'Bearer {token}'}
        ids = [c.post('/api/v1/bookings', json=booking(requestKey=f'd{i}', start=f'1{i}:00', end=f'1{i}:30'), headers=h).json()['id'] for i in range(3)]
        assert ids == ['BK-000001', 'BK-000002', 'BK-000003']
