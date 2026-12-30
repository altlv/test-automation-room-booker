"""TOUR.md, checked: every claim the guided tour makes about the demo data, the rules and the clock.

The tour starts the app with the demo profile and the clock frozen at Monday 4 January 2027, 09:30 (Europe/Berlin);
the demo bookings are on Tuesday 5 January. If a test here fails, the tour text no longer matches the app: fix
whichever one is wrong. Stops are numbered as in TOUR.md.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from booking.config import Clock, Settings
from booking.db import Store

from .conftest import assert_error, run_job, set_clock

TOUR_NOW = datetime(2027, 1, 4, 9, 30, tzinfo=ZoneInfo('Europe/Berlin'))
TUESDAY, SATURDAY = '2027-01-05', '2027-01-09'


@pytest.fixture
def settings(tmp_path):
    """Overrides conftest: the tour's own start (demo data, 09:30)."""
    s = Settings(data_dir=tmp_path / 'state', clock=Clock(TOUR_NOW), enable_test_api=True, run_scheduler=False,
                 log_requests=False, password_iterations=1000, allowed_hosts=('testserver', '127.0.0.1', 'localhost'))
    Store(s).reset('demo')
    return s


def book(user, room, start, end, people=2, date=TUESDAY, key=None, **extra):
    return user.post('/bookings', json={'roomId': room, 'title': 'Tour', 'attendeeCount': people, 'date': date,
                                        'start': start, 'end': end, 'requestKey': key or f'tour-{room}-{date}-{start}-{end}', **extra})


def mine(user, title):
    found = [b for b in user.get('/bookings', params={'from': TUESDAY, 'to': '2027-01-08'}).json()['bookings'] if b['title'] == title]
    assert len(found) == 1, title
    return found[0]


def test_stop2_find_a_room_tuesday_10_to_11(ada):
    rooms = ada.get('/rooms', params={'buildingId': 'B-HQ', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()['rooms']
    status = {r['name']: r['available'] for r in rooms}
    assert status == {'Atlas': False, 'Boreal': True, 'Cedar': False, 'Dune': True, 'Ember': True}


def test_stop3_rules_the_tour_tries(ada, bo, cy):
    assert_error(book(ada, 'R-DUNE', '10:00', '11:00', people=3), 422, 'CAPACITY_EXCEEDED')
    assert book(ada, 'R-BOREAL', '10:00', '11:00').status_code == 201
    assert_error(book(bo, 'R-BOREAL', '10:30', '11:30'), 409, 'BOOKING_CONFLICT')
    assert book(bo, 'R-BOREAL', '11:00', '12:00').status_code == 201  # back-to-back is fine
    assert_error(book(ada, 'R-BOREAL', '13:05', '14:00'), 400, 'VALIDATION_ERROR')  # 15-minute steps: malformed, not a rule
    assert_error(book(ada, 'R-BOREAL', '21:00', '22:00'), 422, 'OUTSIDE_OPENING_HOURS')
    assert_error(book(ada, 'R-BOREAL', '10:00', '11:00', date=SATURDAY), 422, 'WEEKEND_NOT_BOOKABLE')
    assert_error(book(ada, 'R-EMBER', '16:00', '17:00'), 409, 'BOOKING_CONFLICT')  # Ember keeps 15 minutes after 14:00-16:00
    assert book(cy, 'R-EMBER', '16:15', '17:00').status_code == 201
    assert book(ada, 'R-BOREAL', '07:00', '21:30', date='2027-01-06').status_code == 201  # a whole day is allowed
    assert_error(book(ada, 'R-DUNE', '10:00', '11:00', date='2027-01-06'), 422, 'DAILY_QUOTA_EXCEEDED')  # but no more that day
    assert_error(book(ada, 'R-KILN', '09:00', '12:00'), 422, 'DURATION_TOO_LONG')  # Kiln: 2 hours at most


def test_stop3_same_request_twice_books_once(ada):
    first = book(ada, 'R-BOREAL', '16:00', '17:00', key='tour-twice')
    again = book(ada, 'R-BOREAL', '16:00', '17:00', key='tour-twice')
    assert first.status_code == 201 and again.status_code in (200, 201)
    assert again.json()['id'] == first.json()['id']


def test_stop4_my_bookings_and_check_in_times(ada):
    pairing = mine(ada, 'Pairing: flaky suite')
    assert (pairing['start'], pairing['checkInOpensAt'], pairing['checkInOpen']) == ('09:30', '09:20', False)
    assert mine(ada, '1:1 with manager')['private'] is True


def test_stop5_cy_books_for_ada_and_the_boardroom_needs_approval(ada, cy):
    created = book(cy, 'R-AURORA', '14:00', '15:00', people=10, organizerId='U-ADA')
    assert created.status_code == 201, created.text
    assert created.json()['status'] == 'pending'
    assert mine(ada, 'Tour')['id'] == created.json()['id']  # Ada owns it, Cy made it
    assert book(ada, 'R-AURORA', '15:00', '16:00', key='tour-ada').json()['status'] == 'pending'  # Ada may ask for it herself, too


def test_stop6_fran_approves_and_sees_removed_bookings(ada, as_user):
    fran = as_user('fran')
    pending = [b for b in fran.get('/bookings', params={'status': 'pending'}).json()['bookings'] if b['title'] == 'Board preparation']
    assert len(pending) == 1
    assert fran.post(f"/bookings/{pending[0]['id']}/approve").json()['status'] == 'active'
    one = mine(ada, '1:1 with manager')
    assert ada.post(f"/bookings/{one['id']}/cancel", json={'reason': 'Tour'}, headers={'If-Match': f'"{one["version"]}"'}).status_code == 200
    removed = fran.get('/bookings', params={'from': TUESDAY, 'to': TUESDAY, 'status': 'cancelled,released,rejected'}).json()['bookings']
    assert [b['title'] for b in removed] == ['1:1 with manager']


def test_stop6_support_inbox_and_help(ada, as_user):
    fran = as_user('fran')
    inbox = fran.get('/support/inbox').json()
    assert {(r['id'], r['status']) for r in inbox['requests']} == {('SR-DEMO1', 'open'), ('SR-DEMO2', 'answered')}
    assert [r['id'] for r in ada.get('/me/support-requests').json()['requests']] == ['SR-DEMO2']
    assert ada.get('/support/requests/SR-DEMO1').status_code == 404  # Bo's request: not Ada's business


def test_stop8_clock_check_in_and_no_shows(client, ada, as_user):
    set_clock(client, '2027-01-05T09:25')
    pairing = mine(ada, 'Pairing: flaky suite')
    assert pairing['checkInOpen'] is True
    assert ada.post(f"/bookings/{pairing['id']}/check-in").status_code == 200
    set_clock(client, '2027-01-05T09:50')
    assert len(run_job(client, 'release-no-shows')) == 2
    fran = as_user('fran')
    released = {b['title'] for b in fran.get('/bookings', params={'from': TUESDAY, 'to': TUESDAY, 'status': 'released'}).json()['bookings']}
    # Cedar 09:00 Berlin, and Fjord 10:00 Helsinki (= 09:00 Berlin): nobody checked in within 15 minutes.
    assert released == {'Sprint review', 'North team planning'}
    assert mine(ada, 'Pairing: flaky suite')['status'] == 'checked_in'
