"""CONF-01 (booking rules) and CONF-02 (buildings and opening hours), changed while the app runs."""
from fastapi.testclient import TestClient
import pytest

from booking.api import create_app

from .conftest import Api, TUESDAY, WEDNESDAY, assert_error, booking, outbox

DEFAULTS = {'maxDurationMinutes': 870, 'horizonDays': 60, 'approvalAbove': 12, 'quotaActiveBookings': 10, 'quotaDailyMinutes': 870}
WEEK = dict.fromkeys(('mon', 'tue', 'wed', 'thu', 'fri'), ['07:00', '21:30'])


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def rules(user):
    return ok(user.get('/settings'))['rules']


def test_conf01_the_defaults(fran):
    shown = ok(fran.get('/settings'))
    assert shown['rules'] == shown['defaults'] == DEFAULTS


def test_conf01_the_longest_booking(ada, fran):
    ok(fran.patch('/settings', json={'maxDurationMinutes': 60}))
    assert_error(ada.post('/bookings', json=booking(end='11:15')), 422, 'DURATION_TOO_LONG')
    assert ok(ada.post('/bookings', json=booking(end='11:00')))['end'] == '11:00'
    assert ok(ada.get('/rooms/R-KILN'))['policies']['maxDurationMinutes'] == 60          # a room's own two hours no longer apply
    assert ok(ada.get('/config'))['rules']['maxDurationMinutes'] == 60                   # the pages read it here


def test_conf01_a_room_keeps_its_own_shorter_limit(ada, fran):
    ok(fran.patch('/settings', json={'maxDurationMinutes': 240}))
    assert ok(ada.get('/rooms/R-KILN'))['policies']['maxDurationMinutes'] == 120


@pytest.mark.parametrize('days, last, beyond', [(1, '2027-01-05', '2027-01-06'), (7, '2027-01-11', '2027-01-12')])
def test_conf01_how_far_ahead(ada, fran, days, last, beyond):
    ok(fran.patch('/settings', json={'horizonDays': days}))
    assert_error(ada.post('/bookings', json=booking(date=beyond)), 422, 'BEYOND_BOOKING_HORIZON')
    ok(ada.post('/bookings', json=booking(date=last)))


def test_conf01_when_approval_is_needed(ada, fran):
    ok(fran.patch('/settings', json={'approvalAbove': 5}))
    assert ok(ada.post('/bookings', json=booking(attendeeCount=5)))['status'] == 'active'
    assert ok(ada.post('/bookings', json=booking(attendeeCount=6, date=WEDNESDAY, requestKey='K2')))['status'] == 'pending'


def test_conf01_limits_per_person(ada, fran):
    ok(fran.patch('/settings', json={'maxDurationMinutes': 120, 'quotaDailyMinutes': 120, 'quotaActiveBookings': 2}))
    ok(ada.post('/bookings', json=booking(end='12:00')))
    assert_error(ada.post('/bookings', json=booking(start='13:00', end='13:15', requestKey='K2')), 422, 'DAILY_QUOTA_EXCEEDED')
    ok(ada.post('/bookings', json=booking(date=WEDNESDAY, requestKey='K3')))
    assert_error(ada.post('/bookings', json=booking(date='2027-01-07', requestKey='K4')), 422, 'BOOKING_LIMIT_REACHED')


def test_conf01_bookings_already_made_stay_as_they_are(ada, fran):
    held = ok(ada.post('/bookings', json=booking(end='14:00', attendeeCount=8)))
    ok(fran.patch('/settings', json={'maxDurationMinutes': 60, 'horizonDays': 1, 'approvalAbove': 2}))
    now = ok(ada.get(f"/bookings/{held['id']}"))
    assert (now['status'], now['end'], now['version']) == ('active', '14:00', held['version'])


def test_conf01_a_change_is_kept_over_a_restart_and_null_restores_the_default(settings, fran):
    ok(fran.patch('/settings', json={'horizonDays': 90, 'approvalAbove': 20}))
    fresh = type(settings)(data_dir=settings.data_dir, clock=settings.clock, enable_test_api=True, run_scheduler=False, log_requests=False,
                           password_iterations=1000, allowed_hosts=settings.allowed_hosts)
    with TestClient(create_app(fresh)) as client:
        again = Api(client, client.post('/api/v1/test/session', json={'username': 'fran'}).json()['apiToken'])
        assert rules(again) == DEFAULTS | {'horizonDays': 90, 'approvalAbove': 20}
        assert ok(again.patch('/settings', json={'horizonDays': None}))['rules'] == DEFAULTS | {'approvalAbove': 20}


def test_conf01_a_fixture_reset_restores_the_defaults(client, fran, as_user):
    ok(fran.patch('/settings', json={'horizonDays': 90}))
    client.post('/api/v1/test/reset')
    assert ok(client.get('/api/v1/config'))['rules']['horizonDays'] == 60


@pytest.mark.parametrize('name, low, high, step', [('maxDurationMinutes', 15, 1440, 15), ('horizonDays', 1, 365, 1), ('approvalAbove', 1, 500, 1),
                                                   ('quotaActiveBookings', 1, 200, 1), ('quotaDailyMinutes', 15, 1440, 15)])
def test_conf01_lowest_and_highest_value(fran, name, low, high, step):
    room = {'maxDurationMinutes': 15, 'quotaDailyMinutes': 1440}
    for good in (low, high):
        assert ok(fran.patch('/settings', json=room | {name: good}))['rules'][name] == good
    kept = rules(fran)
    for bad in (low - step, high + step, str(low), 1.5, True, *([low + 1] if step > 1 else [])):
        assert_error(fran.patch('/settings', json={name: bad}), 400, 'VALIDATION_ERROR')
    assert rules(fran) == kept


def test_conf01_the_daily_limit_cannot_be_below_the_longest_booking(fran):
    assert_error(fran.patch('/settings', json={'quotaDailyMinutes': 240}), 400, 'VALIDATION_ERROR')
    assert rules(fran) == DEFAULTS
    ok(fran.patch('/settings', json={'quotaDailyMinutes': 240, 'maxDurationMinutes': 240}))


@pytest.mark.parametrize('body, code', [({}, 'VALIDATION_ERROR'), ({'sessionIdleHours': 99}, 'UNKNOWN_FIELD'), ({'horizonDays': 90, 'password_iterations': 1}, 'UNKNOWN_FIELD')])
def test_conf01_only_booking_rules_can_be_changed_here(fran, body, code):
    assert_error(fran.patch('/settings', json=body), 400, code)
    assert rules(fran) == DEFAULTS


def test_conf01_aud01_a_change_is_in_the_audit_log_once(fran):
    ok(fran.patch('/settings', json={'horizonDays': 90}))
    ok(fran.patch('/settings', json={'horizonDays': 90}))
    [entry] = ok(fran.get('/audit', params={'entity': 'configuration'}))['entries']
    assert (entry['actor'], entry['before']['horizonDays'], entry['after']['horizonDays']) == ('U-FRAN', 60, 90)


# ---------- CONF-02: opening hours ----------
def test_conf02_shorter_hours_first_name_the_bookings_they_would_cancel(client, ada, bo, fran):
    inside, early, late = (ok(user.post('/bookings', json=booking(start=start, end=end, requestKey=start)))
                           for user, start, end in ((ada, '08:00', '18:00'), (ada, '07:00', '08:00'), (bo, '18:00', '18:15')))
    hours = {'openingHours': dict.fromkeys(WEEK, ['08:00', '18:00'])}
    refused = assert_error(fran.patch('/buildings/B-HQ', json=hours), 409, 'BOOKINGS_OUTSIDE_HOURS')
    assert [d['bookingId'] for d in refused['details']] == [early['id'], late['id']]
    assert [b for b in ok(ada.get('/buildings'))['buildings'] if b['id'] == 'B-HQ'][0]['openingHours']['mon'] == ['07:00', '21:30']
    ok(fran.patch('/buildings/B-HQ', params={'cancelOutside': 'true'}, json=hours))
    states = {b['id']: (b['status'], b['cancelReason']) for b in ok(fran.get('/bookings'))['bookings']}
    assert states == {inside['id']: ('active', None), early['id']: ('cancelled', 'HOURS_CHANGED'), late['id']: ('cancelled', 'HOURS_CHANGED')}
    assert {n['recipientId'] for n in outbox(client, type='BOOKING_CANCELLED')} == {'U-ADA', 'U-BO'}


def test_conf02_a_weekday_that_closes_counts_too_and_other_buildings_do_not(ada, fran):
    held = ok(ada.post('/bookings', json=booking()))
    ok(ada.post('/bookings', json=booking(roomId='R-MILL', requestKey='K2', start='12:00', end='13:00')))
    refused = assert_error(fran.patch('/buildings/B-HQ', json={'openingHours': {k: v for k, v in WEEK.items() if k != 'tue'}}), 409, 'BOOKINGS_OUTSIDE_HOURS')
    assert refused['details'] == [{'bookingId': held['id'], 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}]


def test_conf02_longer_hours_and_a_new_name_touch_no_booking(ada, fran):
    held = ok(ada.post('/bookings', json=booking()))
    changed = ok(fran.patch('/buildings/B-HQ', json={'name': 'Harbour House', 'address': 'Pier 1', 'openingHours': WEEK | {'sat': ['09:00', '12:00']}}))
    assert (changed['name'], changed['address'], changed['openingHours']['sat']) == ('Harbour House', 'Pier 1', ['09:00', '12:00'])
    assert ok(ada.get(f"/bookings/{held['id']}"))['status'] == 'active'
    ok(ada.post('/bookings', json=booking(date='2027-01-09', start='09:00', end='10:00', requestKey='sat')))
