"""Rules that a fourth random sample of small bugs (seed 4, 2026-12-30) showed nobody checked on the server. Expected values
come from REQUIREMENTS.md; the name says which rule."""
import sqlite3

import pytest

from .conftest import MONDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox, run_job, set_clock
from .test_measured_gaps_3 import logged, ok

SLOT = {'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


# ---------- maintenance (ROOM-06): it behaves like a booking, so back to back is fine (BR-10) ----------
@pytest.mark.parametrize('start, end, status', [('11:00', '12:00', 201), ('13:00', '14:00', 201), ('11:00', '12:15', 409), ('12:45', '14:00', 409)])
def test_room06_br10_a_booking_may_touch_maintenance_but_not_overlap_it(ada, fran, start, end, status):
    ok(fran.post('/rooms/R-BOREAL/maintenance', json={'date': TUESDAY, 'start': '12:00', 'end': '13:00', 'reason': 'Lamp'}))
    answer = ada.post('/bookings', json=booking(date=TUESDAY, start=start, end=end))
    assert answer.status_code == status, answer.text
    held = [(b['start'], b['end']) for b in ok(ada.get('/bookings', params={'date': TUESDAY}))['bookings']]
    assert held == ([(start, end)] if status == 201 else [])


def test_srch03_a_days_schedule_lists_only_the_maintenance_of_that_room_on_that_day(ada, fran):
    for room, day, reason in (('R-BOREAL', TUESDAY, 'this one'), ('R-BOREAL', WEDNESDAY, 'another day'), ('R-CEDAR', TUESDAY, 'another room')):
        ok(fran.post(f'/rooms/{room}/maintenance', json={'date': day, 'start': '12:00', 'end': '13:00', 'reason': reason}))
    shown = ok(ada.get('/rooms/R-BOREAL/schedule', params={'date': TUESDAY}))['maintenance']
    assert [m['reason'] for m in shown] == ['this one']


# ---------- who is told what ----------
def test_notif04_a_switched_off_type_stays_off_for_that_person_and_that_type_only(client, ada, bo):
    """Bo switches one type off. Ada still gets it, and Bo still gets the others."""
    ok(bo.put('/me/notification-preferences', json={'BOOKING_CREATED': False}))
    ok(ada.post('/bookings', json=booking(requestKey='A')))
    bos = ok(bo.post('/bookings', json=booking(requestKey='B', start='13:00', end='14:00')))
    ok(bo.post(f"/bookings/{bos['id']}/cancel"))
    told = {(m['recipientId'], m['type']) for m in outbox(client)}
    assert ('U-ADA', 'BOOKING_CREATED') in told
    assert ('U-BO', 'BOOKING_CANCELLED') in told
    assert ('U-BO', 'BOOKING_CREATED') not in told


def test_br21_the_people_told_of_a_cancellation_read_the_reason_if_one_was_given(client, ada, bo):
    for key, start, reason in (('with', '10:00', 'Moved online'), ('without', '13:00', None)):
        held = ok(ada.post('/bookings', json=booking(requestKey=key, title=key, start=start, end=f'{int(start[:2]) + 1}:00', attendees=['U-BO'])))
        ok(ada.post(f"/bookings/{held['id']}/cancel", json={'reason': reason} if reason else None))
    bodies = {m['subject']: m['body'] for m in outbox(client) if m['type'] == 'BOOKING_CANCELLED' and m['recipientId'] == 'U-BO'}
    assert bodies['Cancelled: with'].endswith('Reason: Moved online')
    assert 'Reason' not in bodies['Cancelled: without']


def test_notif06_chk01_the_reminder_says_check_in_opens_ten_minutes_before_the_start(client, ada):
    ok(ada.post('/bookings', json=booking(date=MONDAY, start='10:00', end='11:00')))
    set_clock(client, '2027-01-04T09:45')
    run_job(client, 'send-reminders')
    [reminder] = [m for m in outbox(client) if m['type'] == 'BOOKING_REMINDER']
    assert 'Check-in opens at 09:50' in reminder['body']


# ---------- waitlist ----------
def test_br25_the_waitlist_filters_narrow_each_other(ada, bo, cy, fran):
    ok(cy.post('/bookings', json=booking(roomId='R-BOREAL')))
    ok(cy.post('/bookings', json=booking(roomId='R-FJORD', requestKey='K2')))
    for who, room in ((ada, 'R-BOREAL'), (bo, 'R-BOREAL'), (bo, 'R-FJORD')):
        ok(who.post('/waitlist', json={'roomId': room, **SLOT}))
    listed = ok(fran.get('/waitlist', params={'buildingId': 'B-HQ', 'contact': 'U-BO', 'status': 'waiting'}))['entries']
    assert [(e['userId'], e['roomId']) for e in listed] == [('U-BO', 'R-BOREAL')]


def test_aud01_leaving_a_waitlist_is_logged_with_who_and_what(ada, bo, fran):
    ok(ada.post('/bookings', json=booking()))
    entry = ok(bo.post('/waitlist', json={'roomId': 'R-BOREAL', **SLOT}))
    ok(bo.delete(f"/waitlist/{entry['id']}"))
    [line] = logged(fran, 'WAITLIST_LEFT')
    assert (line['actor'], line['entity'], line['entityId']) == ('U-BO', 'waitlist', entry['id'])
    assert (line['before']['status'], line['after']['status']) == ('waiting', 'left')


# ---------- series ----------
def test_rec01_a_series_may_end_on_the_day_it_starts(ada):
    body = booking(requestKey='S') | {'recurrence': {'frequency': 'daily', 'until': TUESDAY}, 'mode': 'all_or_nothing'}
    assert [b['date'] for b in ok(ada.post('/series', json=body))['bookings']] == [TUESDAY]


# ---------- input that must be refused ----------
@pytest.mark.parametrize('text', ['10:x0', '10:0x', 'x0:00', '10-00', '1000', '10:000'])
def test_br05_api01_a_malformed_time_is_a_clear_refusal_never_a_server_error(ada, text):
    assert_error(ada.post('/bookings', json=booking(start=text)), 400, 'VALIDATION_ERROR')


@pytest.mark.parametrize('day', ['1999-12-31', '2101-01-01'])
def test_api01_a_date_outside_the_years_allowed_is_told_which_years_are(ada, day):
    error = assert_error(ada.post('/bookings', json=booking(date=day)), 400, 'VALIDATION_ERROR')
    assert 'between 2000 and 2100' in error['message']


def test_api08_an_unknown_field_of_a_closure_is_refused_and_nothing_is_closed(ada, fran):
    assert_error(fran.post('/buildings/B-HQ/closures', json={'name': 'Party', 'date': TUESDAY, 'untill': '12:00'}), 400, 'UNKNOWN_FIELD')
    ok(ada.post('/bookings', json=booking()))


def test_room07_an_unknown_room_policy_is_refused_and_the_room_stays_as_it_was(ada, fran):
    before = ok(ada.get('/rooms/R-BOREAL'))
    assert_error(fran.patch('/rooms/R-BOREAL', json={'policies': {'needsApproval': True}}), 400, 'VALIDATION_ERROR')
    assert ok(ada.get('/rooms/R-BOREAL')) == before


def test_room01_a_room_id_has_at_most_24_characters(fran):
    room = {'buildingId': 'B-HQ', 'name': 'Long', 'floor': 1, 'capacity': 4}
    longest = 'R-' + 'X' * 22
    assert ok(fran.post('/rooms', json=room | {'id': longest}))['id'] == longest
    assert_error(fran.post('/rooms', json=room | {'id': longest + 'X', 'name': 'Longer'}), 400, 'VALIDATION_ERROR')


@pytest.mark.parametrize('span', [['09:00', '09:00'], ['17:00', '09:00']])
def test_conf02_a_building_must_open_before_it_closes(ada, fran, span):
    hours = {b['id']: b['openingHours'] for b in ok(ada.get('/buildings'))['buildings']}['B-HQ']
    assert_error(fran.patch('/buildings/B-HQ', json={'openingHours': hours | {'tue': span}}), 400, 'VALIDATION_ERROR')
    assert {b['id']: b['openingHours'] for b in ok(ada.get('/buildings'))['buildings']}['B-HQ'] == hours


# ---------- operations ----------
def test_nfr14_health_says_unavailable_when_the_database_cannot_be_read(anon, settings):
    assert ok(anon.get('/health'))['database'] == 'ok'
    with sqlite3.connect(settings.db_path) as raw:
        raw.execute('DROP TABLE meta')
    answer = anon.get('/health')
    assert (answer.status_code, answer.json()['database']) == (503, 'unavailable')
