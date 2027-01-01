"""Booking rules BR-01..BR-23 (REQUIREMENTS.md section 3.4)."""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from booking.bookings import BookingService
from booking.db import Store
from booking.errors import AppError
from booking.model import load_actor
from .conftest import MONDAY, SATURDAY, TUESDAY, WEDNESDAY, assert_error, booking, set_clock


def all_bookings(api, **params):
    return api.get('/bookings', params=params).json()['bookings']


# ---------- BR-01..BR-13 (carried over from v2) ----------
def test_br02_br14_create_returns_201_owned_by_signed_in_user(ada):
    response = ada.post('/bookings', json=booking(title='  Planning  '))
    assert response.status_code == 201
    created = response.json()
    assert created['id'].startswith('BK-') and created['status'] == 'active' and created['version'] == 1
    assert (created['title'], created['organizerId'], created['organizerAlias'], created['createdBy']) == ('Planning', 'U-ADA', 'Ada Lindqvist', 'U-ADA')
    assert created['timeZone'] == 'Europe/Berlin' and created['buildingId'] == 'B-HQ'
    assert ada.get(f"/bookings/{created['id']}").json() == created
    assert all_bookings(ada) == [created]


def test_br11_replay_same_key_returns_original_without_new_booking(ada):
    first = ada.post('/bookings', json=booking()).json()
    replay = ada.post('/bookings', json=booking())
    assert replay.status_code == 200 and replay.json() == first
    assert len(all_bookings(ada)) == 1


def test_br11_reusing_key_for_different_booking_or_by_another_user_conflicts(ada, bo):
    ada.post('/bookings', json=booking())
    assert_error(ada.post('/bookings', json=booking(start='12:00', end='13:00')), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert_error(bo.post('/bookings', json=booking()), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert len(all_bookings(ada)) == 1


@pytest.mark.parametrize('start,end', [('10:00', '11:00'), ('09:30', '10:15'), ('10:45', '11:30'), ('09:00', '12:00'), ('10:15', '10:30')])
def test_br10_overlap_is_rejected(ada, bo, start, end):
    existing = ada.post('/bookings', json=booking()).json()
    error = assert_error(bo.post('/bookings', json=booking(requestKey='K2', start=start, end=end)), 409, 'BOOKING_CONFLICT')
    assert error['details'][0] | {} == {'conflictType': 'booking', 'conflictingBookingId': existing['id'], 'start': '10:00', 'end': '11:00'}
    assert len(all_bookings(ada)) == 1


@pytest.mark.parametrize('start,end', [('09:00', '10:00'), ('11:00', '12:00')])
def test_br10_back_to_back_is_allowed(ada, bo, start, end):
    first = ada.post('/bookings', json=booking())
    assert first.status_code == 201, first.text                # without it, the slot next to it proves nothing
    second = bo.post('/bookings', json=booking(requestKey='K2', start=start, end=end))
    assert second.status_code == 201, second.text
    assert {(b['id'], b['start'], b['status']) for b in all_bookings(ada)} == {
        (first.json()['id'], '10:00', 'active'), (second.json()['id'], start, 'active')}


def test_br04_capacity_boundary(ada):  # Boreal seats 8
    assert ada.post('/bookings', json=booking(attendeeCount=8)).status_code == 201
    assert_error(ada.post('/bookings', json=booking(requestKey='K2', attendeeCount=9, start='12:00', end='13:00')), 422, 'CAPACITY_EXCEEDED')


@pytest.mark.parametrize('field,value,status,code', [
    ('roomId', 'R-NOPE', 404, 'ROOM_NOT_FOUND'),
    ('title', '   ', 400, 'VALIDATION_ERROR'),
    ('title', 'x' * 81, 400, 'VALIDATION_ERROR'),
    ('requestKey', '', 400, 'VALIDATION_ERROR'),
    ('requestKey', None, 400, 'VALIDATION_ERROR'),
    ('attendeeCount', 0, 400, 'VALIDATION_ERROR'),
    ('attendeeCount', '4', 400, 'VALIDATION_ERROR'),
    ('date', '2027-02-30', 400, 'VALIDATION_ERROR'),
    ('date', '4.1.2027', 400, 'VALIDATION_ERROR'),
    ('start', '9:00', 400, 'VALIDATION_ERROR'),
    ('start', '10:10', 400, 'VALIDATION_ERROR'),
    ('end', '09:00', 400, 'VALIDATION_ERROR'),
    ('date', SATURDAY, 422, 'WEEKEND_NOT_BOOKABLE'),
    ('date', '2027-03-08', 422, 'BEYOND_BOOKING_HORIZON'),
    ('private', 'yes', 400, 'VALIDATION_ERROR'),
    ('attendees', 'U-BO', 400, 'VALIDATION_ERROR'),
    ('attendees', ['U-NOPE'], 422, 'UNKNOWN_USER'),
    ('organizerAlias', 'Ada', 400, 'UNKNOWN_FIELD'),
])
def test_invalid_requests_are_rejected_without_state_change(ada, field, value, status, code):
    assert_error(ada.post('/bookings', json=booking(**{field: value})), status, code)
    assert all_bookings(ada) == []


@pytest.mark.parametrize('start,end,ok', [('07:00', '08:00', False), ('08:15', '09:00', True), ('06:45', '08:30', False),
                                          ('20:30', '21:30', True), ('20:30', '21:45', False)])
def test_br07_br09_opening_hours_and_past(ada, start, end, ok):
    response = ada.post('/bookings', json=booking(date=MONDAY, start=start, end=end))
    if ok:
        assert response.status_code == 201
    else:
        assert response.status_code == 422 and response.json()['error']['code'] in ('OUTSIDE_OPENING_HOURS', 'BOOKING_IN_PAST')


def test_br07_opening_hours_differ_per_building(ada, fran):
    # An admin lets West Lab close at 15:00 on Fridays; it uses Europe/London time.
    assert fran.patch('/buildings/B-WEST', json={'openingHours': {'thu': ['07:00', '21:30'], 'fri': ['07:00', '15:00']}}).status_code == 200
    assert_error(ada.post('/bookings', json=booking(roomId='R-MILL', date='2027-01-08', start='14:30', end='15:30')), 422, 'OUTSIDE_OPENING_HOURS')
    assert ada.post('/bookings', json=booking(roomId='R-MILL', date='2027-01-08', start='14:00', end='15:00')).status_code == 201


def test_br06_room_policy_overrides_max_duration(ada):  # Kiln allows 2 hours
    assert_error(ada.post('/bookings', json=booking(roomId='R-KILN', attendeeCount=2, start='09:00', end='11:15')), 422, 'DURATION_TOO_LONG')
    assert ada.post('/bookings', json=booking(roomId='R-KILN', attendeeCount=2, start='09:00', end='11:00')).status_code == 201


def test_br09_horizon_boundary(ada):  # 2027-01-04 + 60 days = 2027-03-05, a Friday
    assert ada.post('/bookings', json=booking(date='2027-03-05')).status_code == 201


def test_br09_now_is_building_local(client, ada):
    # 08:00 in Berlin is 07:00 in London: West Lab 07:15 is still in the future.
    assert ada.post('/bookings', json=booking(roomId='R-MILL', date=MONDAY, start='07:15', end='07:30')).status_code == 201
    # 08:00 in Berlin is 09:00 in Helsinki: North Office 08:30 has passed.
    assert_error(ada.post('/bookings', json=booking(roomId='R-FJORD', date=MONDAY, start='08:30', end='09:30', requestKey='K2')), 422, 'BOOKING_IN_PAST')


def test_malformed_and_non_object_bodies(ada):
    assert_error(ada.post('/bookings', content=b'{broken', headers={'Content-Type': 'application/json'}), 400, 'MALFORMED_JSON')
    assert_error(ada.post('/bookings', json=[1, 2]), 400, 'VALIDATION_ERROR')
    assert all_bookings(ada) == []


def test_br12_br21_cancel_frees_slot_is_idempotent_and_keeps_reason(ada, bo):
    first = ada.post('/bookings', json=booking()).json()
    cancelled = ada.post(f"/bookings/{first['id']}/cancel", json={'reason': 'Moved online'})
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert (body['status'], body['cancelReason'], body['cancelNote'], body['version']) == ('cancelled', 'USER_CANCELLED', 'Moved online', 2)
    assert ada.post(f"/bookings/{first['id']}/cancel", json={}).json() == body
    assert ada.post('/bookings', json=booking()).json() == body          # replay never reactivates
    assert bo.post('/bookings', json=booking(requestKey='K2')).status_code == 201


def test_br21_reason_length(ada):
    created = ada.post('/bookings', json=booking()).json()
    assert_error(ada.post(f"/bookings/{created['id']}/cancel", json={'reason': 'x' * 201}), 400, 'VALIDATION_ERROR')


def test_br12_started_booking_cannot_be_cancelled_or_changed(client, ada):
    created = ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='10:00')).json()
    set_clock(client, '2027-01-04T09:00')
    assert_error(ada.post(f"/bookings/{created['id']}/cancel"), 409, 'BOOKING_ALREADY_STARTED')
    assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'Late'}), 409, 'BOOKING_ALREADY_STARTED')


def test_br13_reschedule_ignores_own_slot_and_bumps_version(ada):
    created = ada.post('/bookings', json=booking()).json()
    moved = ada.patch(f"/bookings/{created['id']}", json={'start': '10:30', 'end': '11:30', 'attendeeCount': 6})
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert (body['start'], body['end'], body['attendeeCount'], body['version'], moved.headers['ETag']) == ('10:30', '11:30', 6, 2, '"2"')
    assert ada.get(f"/bookings/{created['id']}").json() == body


@pytest.mark.parametrize('changes,status,code', [
    ({'organizerId': 'U-BO'}, 400, 'UNKNOWN_FIELD'),               # API-08: a booking cannot be handed to somebody else
    ({'roomId': 'R-NOPE'}, 404, 'ROOM_NOT_FOUND'),
    ({'roomId': 5}, 400, 'VALIDATION_ERROR'),
    ({'roomId': 'R-DUNE'}, 422, 'CAPACITY_EXCEEDED'),
    ({}, 400, 'VALIDATION_ERROR'),
    ({'attendeeCount': 9}, 422, 'CAPACITY_EXCEEDED'),
    ({'title': ' '}, 400, 'VALIDATION_ERROR'),
    ({'date': SATURDAY}, 422, 'WEEKEND_NOT_BOOKABLE'),
])
def test_br13_invalid_reschedule_changes_nothing(ada, changes, status, code):
    created = ada.post('/bookings', json=booking()).json()
    assert_error(ada.patch(f"/bookings/{created['id']}", json=changes), status, code)
    assert ada.get(f"/bookings/{created['id']}").json() == created


def test_br13_cancelled_booking_cannot_be_changed(ada):
    created = ada.post('/bookings', json=booking()).json()
    ada.post(f"/bookings/{created['id']}/cancel")
    assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'Back'}), 409, 'BOOKING_CANCELLED')


# ---------- BR-14 organizer and delegation ----------
def test_br14_assistant_books_on_behalf_of_delegator(cy, ada):
    created = cy.post('/bookings', json=booking(organizerId='U-ADA')).json()
    assert (created['organizerId'], created['createdBy']) == ('U-ADA', 'U-CY')
    assert ada.post(f"/bookings/{created['id']}/cancel").status_code == 200


def test_br14_employee_cannot_book_for_someone_else(bo):
    assert_error(bo.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')


def test_br14_unknown_organizer(fran):
    assert_error(fran.post('/bookings', json=booking(organizerId='U-NOPE')), 422, 'UNKNOWN_USER')


# ---------- BR-15 quotas ----------
def test_br15_daily_quota(ada):
    ada.post('/bookings', json=booking(requestKey='a', start='07:00', end='19:00'))
    ada.post('/bookings', json=booking(requestKey='b', start='10:00', end='12:00', roomId='R-CEDAR'))     # 14 hours so far
    error = assert_error(ada.post('/bookings', json=booking(requestKey='c', start='12:00', end='12:45', roomId='R-ATLAS', attendeeCount=2)),
                         422, 'DAILY_QUOTA_EXCEEDED')
    assert error['details'] == [{'bookedMinutes': 840, 'requestedMinutes': 45, 'limitMinutes': 870}]
    assert 'the daily limit is 14h30' in error['message']
    assert ada.post('/bookings', json=booking(requestKey='d', start='12:00', end='12:30', roomId='R-ATLAS', attendeeCount=2)).status_code == 201


def test_br15_active_booking_limit_and_admin_exemption(ada, fran):
    days = ['2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-11', '2027-01-12', '2027-01-13', '2027-01-14', '2027-01-15', '2027-01-18']
    ids = [ada.post('/bookings', json=booking(requestKey=f'q{i}', date=d)).json()['id'] for i, d in enumerate(days)]
    assert_error(ada.post('/bookings', json=booking(requestKey='q11', date='2027-01-19')), 422, 'BOOKING_LIMIT_REACHED')
    ada.post(f'/bookings/{ids[0]}/cancel')
    assert ada.post('/bookings', json=booking(requestKey='q11', date='2027-01-19')).status_code == 201
    for i, d in enumerate(days + ['2027-01-19']):
        assert fran.post('/bookings', json=booking(requestKey=f'f{i}', date=d, roomId='R-CEDAR')).status_code == 201


def test_br15_released_bookings_count_towards_daily_quota(client, ada):
    first = ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='21:00')).json()
    set_clock(client, '2027-01-04T09:15')
    client.post('/api/v1/test/jobs/release-no-shows/run')
    assert ada.get(f"/bookings/{first['id']}").json()['status'] == 'released'
    assert_error(ada.post('/bookings', json=booking(requestKey='K2', date=MONDAY, start='13:00', end='15:45')), 422, 'DAILY_QUOTA_EXCEEDED')


# ---------- BR-16 attendees, BR-17 privacy ----------
def test_br16_attendees_and_count(ada, bo):
    assert_error(ada.post('/bookings', json=booking(attendees=['U-BO', 'U-CY'], attendeeCount=2)), 422, 'ATTENDEE_COUNT_TOO_LOW')
    created = ada.post('/bookings', json=booking(attendees=['U-BO', 'U-CY', 'U-ADA', 'U-BO'], attendeeCount=3)).json()
    assert [a['id'] for a in created['attendees']] == ['U-BO', 'U-CY']        # organizer and duplicates dropped
    assert any(b['id'] == created['id'] for b in all_bookings(bo, mine='true'))


def test_br16_at_most_50_attendees(fran, ada):
    many = [f'U-X{i}' for i in range(51)]
    assert_error(ada.post('/bookings', json=booking(attendees=many, attendeeCount=8)), 400, 'VALIDATION_ERROR')


def test_br17_private_booking_hides_title_from_others(ada, bo, cy, fran, aud):
    created = ada.post('/bookings', json=booking(private=True, title='Salary talk')).json()
    seen_by_bo = bo.get(f"/bookings/{created['id']}").json()
    assert seen_by_bo['private'] is True and 'title' not in seen_by_bo and 'attendees' not in seen_by_bo and 'requestKey' not in seen_by_bo
    for viewer in (ada, cy, fran, aud):
        assert viewer.get(f"/bookings/{created['id']}").json()['title'] == 'Salary talk'
    assert_error(bo.get(f"/bookings/{created['id']}/history"), 403, 'FORBIDDEN')


# ---------- BR-18 approval ----------
def test_br18_large_booking_is_pending_holds_slot_and_can_be_rejected(ada, bo, fran, client):
    created = ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)).json()
    assert created['status'] == 'pending'
    assert_error(bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K2', start='10:30', end='11:30')), 409, 'BOOKING_CONFLICT')
    assert_error(ada.post(f"/bookings/{created['id']}/approve"), 403, 'FORBIDDEN')
    assert_error(fran.post(f"/bookings/{created['id']}/reject", json={}), 400, 'VALIDATION_ERROR')
    rejected = fran.post(f"/bookings/{created['id']}/reject", json={'reason': 'Room reserved for training'}).json()
    assert (rejected['status'], rejected['cancelReason'], rejected['cancelNote'], rejected['decidedBy']) == \
           ('rejected', 'APPROVAL_REJECTED', 'Room reserved for training', 'U-FRAN')
    assert bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K2', start='10:30', end='11:30')).status_code == 201
    notes = client.get('/api/v1/test/outbox', params={'recipient': 'ada', 'type': 'BOOKING_REJECTED'}).json()['notifications']
    assert len(notes) == 1 and 'Room reserved for training' in notes[0]['body']


def test_br18_approval_room_policy_and_approve(cy, fran):
    created = cy.post('/bookings', json=booking(roomId='R-AURORA', attendeeCount=6, organizerId='U-ADA')).json()
    assert created['status'] == 'pending'
    approved = fran.post(f"/bookings/{created['id']}/approve")
    assert approved.json()['status'] == 'active'
    assert_error(fran.post(f"/bookings/{created['id']}/approve"), 409, 'INVALID_STATUS_TRANSITION')


def test_room07_everyone_who_may_book_can_ask_for_a_room_that_needs_approval(ada, cy, fran):
    for person, start, end in ((ada, '09:00', '10:00'), (cy, '10:00', '11:00'), (fran, '11:00', '12:00')):
        created = person.post('/bookings', json=booking(roomId='R-AURORA', attendeeCount=4, start=start, end=end, requestKey=f'K-{start}'))
        assert created.status_code == 201, created.text
        assert fran.get(f"/bookings/{created.json()['id']}").json()['status'] == 'pending'


def test_br18_moving_an_approved_booking_needs_new_approval(cy, fran):
    created = cy.post('/bookings', json=booking(roomId='R-AURORA', attendeeCount=6)).json()
    fran.post(f"/bookings/{created['id']}/approve")
    renamed = cy.patch(f"/bookings/{created['id']}", json={'title': 'Board prep'}).json()
    assert renamed['status'] == 'active'
    moved = cy.patch(f"/bookings/{created['id']}", json={'start': '13:00', 'end': '14:00'}).json()
    assert moved['status'] == 'pending'


def test_br18_a_request_waits_until_its_start_and_then_lapses_with_a_reason(client, ada):
    created = ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)).json()      # Tuesday 10:00
    for still_waiting in ('2027-01-04T10:00', '2027-01-05T09:59'):
        set_clock(client, still_waiting)
        assert client.post('/api/v1/test/jobs/reject-stale-pending/run').json()['changed'] == []
        assert ada.get(f"/bookings/{created['id']}").json()['status'] == 'pending'
    set_clock(client, '2027-01-05T10:00')
    assert client.post('/api/v1/test/jobs/reject-stale-pending/run').json()['changed'] == [created['id']]
    assert ada.get(f"/bookings/{created['id']}").json()['status'] == 'rejected'
    told = client.get('/api/v1/test/outbox', params={'recipient': 'ada', 'type': 'BOOKING_REJECTED'}).json()['notifications']
    assert len(told) == 1 and 'Nobody decided before it was due to start' in told[0]['body']


def test_br18_a_request_for_today_can_be_approved_until_its_start_and_not_after(client, ada, fran):
    first, second = (ada.post('/bookings', json=booking(roomId='R-AURORA', date=MONDAY, start=start, end=end, requestKey=start)).json()
                     for start, end in (('10:00', '11:00'), ('11:00', '12:00')))
    assert client.post('/api/v1/test/jobs/reject-stale-pending/run').json()['changed'] == []
    set_clock(client, '2027-01-04T08:59')                          # 09:59 in Aurora's building, which is an hour ahead
    assert fran.post(f"/bookings/{first['id']}/approve").json()['status'] == 'active'
    set_clock(client, '2027-01-04T10:00')                          # 11:00 there; the job has not run yet
    assert_error(fran.post(f"/bookings/{second['id']}/approve"), 409, 'BOOKING_ALREADY_STARTED')
    assert ada.get(f"/bookings/{second['id']}").json()['status'] == 'pending'


# ---------- BR-19 optimistic concurrency ----------
def test_br19_stale_version_is_rejected(ada):
    created = ada.post('/bookings', json=booking()).json()
    assert ada.patch(f"/bookings/{created['id']}", json={'start': '10:15', 'end': '11:15'}, headers={'If-Match': '"1"'}).status_code == 200
    error = assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'Tab B'}, headers={'If-Match': '"1"'}), 412, 'PRECONDITION_FAILED')
    assert error['details'] == [{'currentVersion': 2}]
    assert_error(ada.post(f"/bookings/{created['id']}/cancel", headers={'If-Match': 'W/"1"'}), 412, 'PRECONDITION_FAILED')
    assert ada.get(f"/bookings/{created['id']}").json()['title'] == 'Planning'
    assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'x'}, headers={'If-Match': 'abc'}), 400, 'VALIDATION_ERROR')


# ---------- BR-20 cleaning buffer ----------
def test_br20_cleaning_buffer_after_each_booking(fran, bo):  # Ember has a 15-minute buffer
    fran.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=4))
    assert_error(bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K2', start='11:00', end='12:00')), 409, 'BOOKING_CONFLICT')
    assert_error(bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K3', start='09:00', end='10:00')), 409, 'BOOKING_CONFLICT')
    assert bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K4', start='11:15', end='12:00')).status_code == 201
    assert bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K5', start='08:30', end='09:45')).status_code == 201


# ---------- BR-23 status model ----------
def test_br23_invalid_transitions(client, ada, fran):
    created = ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='10:00')).json()
    assert_error(fran.post(f"/bookings/{created['id']}/approve"), 409, 'INVALID_STATUS_TRANSITION')
    set_clock(client, '2027-01-04T09:20')
    client.post('/api/v1/test/jobs/release-no-shows/run')
    assert_error(ada.post(f"/bookings/{created['id']}/check-in"), 409, 'INVALID_STATUS_TRANSITION')
    assert_error(ada.post(f"/bookings/{created['id']}/cancel"), 409, 'INVALID_STATUS_TRANSITION')
    assert_error(ada.patch(f"/bookings/{created['id']}", json={'title': 'x'}), 409, 'INVALID_STATUS_TRANSITION')


def test_list_filters_and_paging(ada, bo, fran):
    for i, start in enumerate(['08:00', '09:00', '10:00', '11:00', '12:00']):
        fran.post('/bookings', json=booking(requestKey=f'p{i}', start=start, end=f'{int(start[:2]) + 1:02d}:00'))
    b = bo.post('/bookings', json=booking(requestKey='bo', roomId='R-CEDAR')).json()
    bo.post(f"/bookings/{b['id']}/cancel")
    page1 = ada.get('/bookings', params={'limit': 2}).json()
    assert len(page1['bookings']) == 2 and page1['total'] == 6 and page1['nextCursor']
    page2 = ada.get('/bookings', params={'limit': 2, 'cursor': page1['nextCursor']}).json()
    assert {x['id'] for x in page1['bookings']}.isdisjoint({x['id'] for x in page2['bookings']})
    assert [x['id'] for x in all_bookings(ada, organizer='bo')] == [b['id']]
    assert len(all_bookings(ada, status='active')) == 5
    assert len(all_bookings(ada, status='active,cancelled')) == 6
    assert all_bookings(ada, date=WEDNESDAY) == []
    assert_error(ada.get('/bookings', params={'status': 'gone'}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/bookings', params={'limit': 201}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/bookings', params={'cursor': '!!'}), 400, 'VALIDATION_ERROR')


def test_nfr01_concurrent_requests_for_one_slot_create_exactly_one_booking(settings):
    store = Store(settings)
    service = BookingService(store, settings)
    with store.read() as connection:
        actors = {name: load_actor(connection, uid) for name, uid in (('a', 'U-ADA'), ('b', 'U-BO'), ('c', 'U-CY'), ('f', 'U-FRAN'))}
    barrier = threading.Barrier(12)

    def attempt(i):
        barrier.wait(timeout=5)
        try:
            return service.create(list(actors.values())[i % 4], booking(requestKey=f'race-{i}'))[1]
        except AppError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count(True) == 1 and results.count('BOOKING_CONFLICT') == 11
    assert len(service.list(actors['f'], status='active')['bookings']) == 1


def test_nfr12_now_follows_daylight_saving_in_the_building_zone(client, ada):
    # Berlin switches to summer time at 02:00 on 28 March 2027, London an hour later in its own time.
    set_clock(client, '2027-03-29T05:50+00:00')        # 07:50 in Berlin (summer time), 06:50 in London
    assert_error(ada.post('/bookings', json=booking(date='2027-03-29', start='07:45', end='08:00', requestKey='dst2')), 422, 'BOOKING_IN_PAST')
    created = ada.post('/bookings', json=booking(date='2027-03-29', start='08:00', end='09:00', requestKey='dst3')).json()
    assert (created['start'], created['timeZone']) == ('08:00', 'Europe/Berlin')
    assert ada.post('/bookings', json=booking(roomId='R-MILL', date='2027-03-29', start='07:00', end='07:30', requestKey='dst4')).status_code == 201


def test_br23_pending_booking_can_be_cancelled_by_its_organizer_and_frees_the_slot(ada, bo, fran):
    # BR-23 allows pending -> cancelled; the state-transition coverage showed no test made that change.
    created = ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)).json()
    assert created['status'] == 'pending'
    cancelled = ada.post(f"/bookings/{created['id']}/cancel", json={'note': 'Plans changed'})
    assert cancelled.status_code == 200, cancelled.text
    assert (cancelled.json()['status'], cancelled.json()['cancelReason']) == ('cancelled', 'USER_CANCELLED')
    assert bo.post('/bookings', json=booking(roomId='R-EMBER', requestKey='K2')).status_code == 201   # the held slot is free
    assert fran.post(f"/bookings/{created['id']}/approve").status_code == 409                         # nothing left to approve
    assert ada.get(f"/bookings/{created['id']}").json()['status'] == 'cancelled'                       # soft delete: still there
