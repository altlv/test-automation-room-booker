"""Recurring bookings REC, check-in CHK, notifications NOTIF, waitlist BR-22, closures CLOS."""
from datetime import datetime

import pytest

from booking.config import Clock
from booking.db import Store
from .conftest import MONDAY, TUESDAY, assert_error, booking, outbox, run_job, set_clock

SERIES = {'roomId': 'R-ATLAS', 'title': 'Stand-up', 'attendeeCount': 3, 'date': '2027-01-11', 'start': '10:00', 'end': '11:00',
          'requestKey': 'S1', 'recurrence': {'frequency': 'weekly', 'weekdays': [0, 2], 'count': 8}}


# ---------- REC ----------
@pytest.mark.parametrize('mode,created', [('skip_conflicts', 7), ('all_or_nothing', 0)])
def test_rec02_conflicting_occurrence(ada, fran, mode, created):  # and REC-04: each date is a booking of its own, with a seriesId
    fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date='2027-01-13', requestKey='blocker'))
    response = ada.post('/series', json=SERIES | {'mode': mode})
    if created:
        body = response.json()
        assert response.status_code == 201 and len(body['bookings']) == 7
        assert body['skipped'] == [{'date': '2027-01-13', 'code': 'BOOKING_CONFLICT', 'message': 'Atlas is already booked 10:00-11:00'}]
        assert {b['seriesId'] for b in body['bookings']} == {body['series']['id']}
    else:
        error = assert_error(response, 409, 'SERIES_CONFLICT')
        assert error['details'][0]['date'] == '2027-01-13'
        assert ada.get('/bookings', params={'mine': 'true'}).json()['bookings'] == []


def test_rec01_daily_series_skips_weekends_and_replays(ada):
    body = ada.post('/series', json=SERIES | {'recurrence': {'frequency': 'daily', 'until': '2027-01-19'}}).json()
    assert [b['date'] for b in body['bookings']] == ['2027-01-11', '2027-01-12', '2027-01-13', '2027-01-14', '2027-01-15', '2027-01-18', '2027-01-19']
    replay = ada.post('/series', json=SERIES | {'recurrence': {'frequency': 'daily', 'until': '2027-01-19'}})
    assert replay.status_code == 200 and replay.json()['series']['id'] == body['series']['id']


@pytest.mark.parametrize('recurrence,code', [
    ({'frequency': 'monthly', 'count': 2}, 'VALIDATION_ERROR'),
    ({'frequency': 'weekly', 'weekdays': [7], 'count': 2}, 'VALIDATION_ERROR'),
    ({'frequency': 'daily', 'count': 53}, 'VALIDATION_ERROR'),
    ({'frequency': 'daily'}, 'VALIDATION_ERROR'),
    ({'frequency': 'daily', 'until': '2027-06-01'}, 'SERIES_BEYOND_HORIZON'),
    ({'frequency': 'weekly', 'weekdays': [0], 'count': 52}, 'SERIES_BEYOND_HORIZON'),
])
def test_rec01_invalid_recurrence(ada, recurrence, code):
    response = ada.post('/series', json=SERIES | {'recurrence': recurrence})
    assert response.status_code in (400, 422) and response.json()['error']['code'] == code


def test_rec03_cancel_this_and_following_and_never_touch_the_past(client, ada):
    body = ada.post('/series', json=SERIES).json()
    occurrences = body['bookings']
    result = ada.post(f"/series/{body['series']['id']}/cancel?scope=following&fromBookingId={occurrences[2]['id']}").json()
    assert [b['id'] for b in result['bookings']] == [o['id'] for o in occurrences[2:]]
    statuses = [b['status'] for b in ada.get('/bookings', params={'seriesId': body['series']['id']}).json()['bookings']]
    assert statuses == ['active', 'active'] + ['cancelled'] * 6
    set_clock(client, '2027-01-11T12:00')        # the first occurrence is now in the past
    changed = ada.patch(f"/series/{body['series']['id']}?scope=all", json={'title': 'Daily sync'}).json()
    assert [b['id'] for b in changed['bookings']] == [occurrences[1]['id']]
    assert ada.get(f"/bookings/{occurrences[0]['id']}").json()['title'] == 'Stand-up'


def test_rec03_series_change_is_all_or_nothing(ada, fran):
    body = ada.post('/series', json=SERIES).json()
    fran.post('/bookings', json=booking(roomId='R-ATLAS', attendeeCount=2, date='2027-01-18', start='11:00', end='12:00', requestKey='x'))
    error = assert_error(ada.patch(f"/series/{body['series']['id']}?scope=all", json={'end': '11:30'}), 409, 'SERIES_CONFLICT')
    assert error['details'][0]['date'] == '2027-01-18'
    assert {b['end'] for b in ada.get('/bookings', params={'seriesId': body['series']['id']}).json()['bookings']} == {'11:00'}
    assert_error(ada.patch(f"/series/{body['series']['id']}?scope=one", json={'title': 'x'}), 400, 'VALIDATION_ERROR')


# ---------- CHK ----------
@pytest.mark.parametrize('when,status,code', [('09:49', 422, 'CHECK_IN_NOT_OPEN'), ('09:50', 200, None), ('10:15', 200, None), ('10:16', 422, 'CHECK_IN_CLOSED')])
def test_chk01_check_in_window(client, ada, when, status, code):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, f'2027-01-04T{when}')
    response = ada.post(f"/bookings/{created['id']}/check-in")
    assert response.status_code == status
    if code:
        assert response.json()['error']['code'] == code
    else:
        assert response.json()['status'] == 'checked_in'


def test_chk01_attendee_and_delegate_can_check_in(client, ada, bo, cy, fran):
    created = ada.post('/bookings', json=booking(date=MONDAY, attendees=['U-BO'])).json()
    set_clock(client, '2027-01-04T10:00')
    assert bo.post(f"/bookings/{created['id']}/check-in").status_code == 200          # attendee
    assert cy.post(f"/bookings/{created['id']}/check-in").json()['status'] == 'checked_in'   # delegate; repeat is harmless


def test_chk02_no_show_is_released_once(client, ada, bo):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:14')
    assert run_job(client, 'release-no-shows') == []
    set_clock(client, '2027-01-04T10:15')
    assert run_job(client, 'release-no-shows') == [created['id']]
    assert run_job(client, 'release-no-shows') == []
    released = ada.get(f"/bookings/{created['id']}").json()
    assert (released['status'], released['cancelReason']) == ('released', 'NO_SHOW')
    free = bo.get('/rooms/R-BOREAL/schedule', params={'date': MONDAY}).json()['free']
    assert free == [{'start': '07:00', 'end': '21:30'}]
    assert len(outbox(client, recipient='ada', type='BOOKING_RELEASED')) == 1


def test_chk04_rooms_without_check_in_are_never_released(client, ada):
    created = ada.post('/bookings', json=booking(roomId='R-DUNE', attendeeCount=1, date=MONDAY)).json()
    set_clock(client, '2027-01-04T10:30')
    assert run_job(client, 'release-no-shows') == []
    assert_error(ada.post(f"/bookings/{created['id']}/check-in"), 422, 'CHECK_IN_NOT_REQUIRED')


def test_chk03_end_early_frees_the_rest(client, ada, bo):
    created = ada.post('/bookings', json=booking(date=MONDAY, start='10:00', end='12:00')).json()
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{created['id']}/check-in")
    set_clock(client, '2027-01-04T10:40')
    ended = ada.post(f"/bookings/{created['id']}/end").json()
    assert (ended['end'], ended['originalEnd']) == ('10:45', '12:00')
    assert bo.post('/bookings', json=booking(date=MONDAY, start='10:45', end='11:45', requestKey='next')).status_code == 201
    assert_error(bo.post(f"/bookings/{created['id']}/end"), 403, 'FORBIDDEN')


# ---------- NOTIF ----------
def test_notif01_change_notifies_organizer_and_attendees_once(client, ada, bo):
    created = ada.post('/bookings', json=booking(attendees=['U-BO'])).json()
    client.delete('/api/v1/test/outbox')
    ada.patch(f"/bookings/{created['id']}", json={'start': '14:00', 'end': '15:00'})
    changed = outbox(client, type='BOOKING_CHANGED')
    assert sorted(n['recipientId'] for n in changed) == ['U-ADA', 'U-BO']
    assert '10:00-11:00' in changed[0]['body'] and '14:00-15:00' in changed[0]['body']


def test_notif03_inbox_unread_and_mark_read(ada, bo):
    ada.post('/bookings', json=booking(attendees=['U-BO']))
    inbox = bo.get('/me/notifications').json()
    assert inbox['unread'] == 1 and inbox['notifications'][0]['type'] == 'BOOKING_CREATED'
    read = bo.post(f"/me/notifications/{inbox['notifications'][0]['id']}/read").json()
    assert read['readAt'] is not None
    assert bo.get('/me/notifications', params={'unread': 'true'}).json()['notifications'] == []
    assert_error(ada.post(f"/me/notifications/{inbox['notifications'][0]['id']}/read"), 404, 'NOTIFICATION_NOT_FOUND')


def test_notif04_preferences_except_mandatory(client, ada, bo, fran):
    assert bo.put('/me/notification-preferences', json={'BOOKING_CREATED': False}).status_code == 200
    assert_error(bo.put('/me/notification-preferences', json={'BOOKING_RELEASED': False}), 400, 'VALIDATION_ERROR')
    assert_error(bo.put('/me/notification-preferences', json={'NOPE': False}), 400, 'VALIDATION_ERROR')
    created = ada.post('/bookings', json=booking(attendees=['U-BO'])).json()
    assert outbox(client, recipient='bo', type='BOOKING_CREATED') == []
    bo.put('/me/notification-preferences', json={'BOOKING_CANCELLED': False})
    fran.post('/buildings/B-HQ/closures?confirm=true', json={'name': 'Move', 'date': TUESDAY})          # system cancellation: delivered anyway
    assert len(outbox(client, recipient='bo', type='BOOKING_CANCELLED')) == 1
    assert created


def test_notif02_notif06_reminder_15_minutes_before_without_a_raw_path(client, ada):
    created = ada.post('/bookings', json=booking(date=MONDAY)).json()
    set_clock(client, '2027-01-04T09:44')
    assert run_job(client, 'send-reminders') == []
    set_clock(client, '2027-01-04T09:45')
    assert run_job(client, 'send-reminders') == [created['id']]
    assert run_job(client, 'send-reminders') == []
    reminder = outbox(client, type='BOOKING_REMINDER')[0]
    # NOTIF-06 (finding E-03): the page links the notification by bookingId; the body holds no raw path to copy.
    assert reminder['bookingId'] == created['id']
    assert '/#' not in reminder['body'] and created['id'] not in reminder['body']


# ---------- BR-22 waitlist ----------
def test_br22_waitlist_offer_claim_and_expiry(client, ada, bo, cy):
    taken = ada.post('/bookings', json=booking()).json()
    assert_error(bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '12:00', 'end': '13:00'}), 409, 'SLOT_AVAILABLE')
    first = bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    second = cy.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    assert (first['status'], first['position'] < second['position']) == ('waiting', True)
    ada.post(f"/bookings/{taken['id']}/cancel")
    entries = {e['id']: e for e in bo.get('/me/waitlist').json()['entries']}
    assert entries[first['id']]['status'] == 'offered'
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'waiting'
    assert len(outbox(client, recipient='bo', type='WAITLIST_OFFER')) == 1
    set_clock(client, '2027-01-04T08:31')
    assert run_job(client, 'expire-waitlist-offers') == [first['id']]
    assert_error(bo.post(f"/waitlist/{first['id']}/claim", json={'title': 'Late', 'attendeeCount': 2, 'requestKey': 'w1'}), 409, 'NO_OPEN_OFFER')
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'offered'
    claimed = cy.post(f"/waitlist/{second['id']}/claim", json={'title': 'Got it', 'attendeeCount': 2, 'requestKey': 'w2'})
    assert claimed.status_code == 201 and claimed.json()['organizerId'] == 'U-CY'
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'claimed'


# ---------- CLOS ----------
def test_clos01_02_04_seeded_holidays_block_bookings(client, ada):
    closures = ada.get('/closures', params={'buildingId': 'B-HQ', 'from': '2027-01-01', 'to': '2027-12-31'}).json()['closures']
    assert "Founders' Day" in [c['name'] for c in closures] and all(c['wholeDay'] for c in closures)
    set_clock(client, '2027-03-01T08:00')
    error = assert_error(ada.post('/bookings', json=booking(date='2027-03-26')), 422, 'BUILDING_CLOSED')
    assert "Founders' Day" in error['message']


@pytest.mark.parametrize('now, years', [
    ('2026-12-22T09:00+01:00', ['2026', '2027']),
    ('2027-12-31T22:30+00:00', ['2027', '2028']),        # 23:30 on New Year's Eve in the office
    ('2027-12-31T23:30+00:00', ['2028', '2029']),        # 00:30 on New Year's Day in the office, still 2027 in UTC
    ('2031-06-02T09:00+02:00', ['2031', '2032'])])
def test_clos04_holidays_cover_this_year_and_the_next_whenever_the_data_is_loaded(settings, now, years):
    """E-21: the holidays used to be fixed dates in 2026 and 2027."""
    settings.clock = Clock(datetime.fromisoformat(now))
    Store(settings).reset()
    with Store(settings).read() as connection:
        rows = connection.execute("SELECT date, name FROM closures WHERE building_id = 'B-HQ' ORDER BY date").fetchall()
    expected = [('01-01', "New Year's Day"), ('03-26', "Founders' Day"), ('05-17', 'Spring Holiday'), ('12-24', 'Winter Eve'), ('12-31', 'Year End')]
    assert [tuple(r) for r in rows] == [(f'{y}-{day}', name) for y in years for day, name in expected]


def test_clos03_partial_closure_cancels_after_confirmation(client, fran, ada):
    inside = ada.post('/bookings', json=booking(start='09:00', end='10:00')).json()
    outside = ada.post('/bookings', json=booking(start='11:00', end='12:00', requestKey='K2')).json()
    error = assert_error(fran.post('/buildings/B-HQ/closures', json={'name': 'Fire drill', 'date': TUESDAY, 'start': '09:30', 'end': '10:30'}),
                         409, 'CLOSURE_AFFECTS_BOOKINGS')
    assert [d['bookingId'] for d in error['details']] == [inside['id']]
    result = fran.post('/buildings/B-HQ/closures?confirm=true', json={'name': 'Fire drill', 'date': TUESDAY, 'start': '09:30', 'end': '10:30'}).json()
    assert result['cancelledBookings'] == [inside['id']]
    assert ada.get(f"/bookings/{outside['id']}").json()['status'] == 'active'
    assert ada.get(f"/bookings/{inside['id']}").json()['cancelReason'] == 'CLOSURE'
    error = assert_error(ada.post('/bookings', json=booking(start='10:00', end='10:30', requestKey='K3')), 422, 'BUILDING_CLOSED')
    assert 'Fire drill' in error['message']
    assert ada.post('/bookings', json=booking(roomId='R-FJORD', start='10:00', end='10:30', requestKey='K4')).status_code == 201
    fran.delete(f"/closures/{result['closure']['id']}")
    assert ada.post('/bookings', json=booking(start='10:00', end='10:30', requestKey='K3')).status_code == 201


def test_clos01_whole_day_closure(fran, ada):
    fran.post('/buildings/B-WEST/closures', json={'name': 'Office move', 'date': TUESDAY})
    assert_error(ada.post('/bookings', json=booking(roomId='R-MILL')), 422, 'BUILDING_CLOSED')
    assert ada.get('/rooms/R-MILL/schedule', params={'date': TUESDAY}).json()['free'] == []
    assert_error(ada.post('/buildings/B-WEST/closures', json={'name': 'Mine', 'date': TUESDAY}), 403, 'FORBIDDEN')


# ---------- NFR-13 privacy jobs ----------
def test_nfr13_old_bookings_and_departed_users_are_anonymized(client, ada, bo, fran):
    created = bo.post('/bookings', json=booking(attendees=['U-ADA'])).json()
    fran.patch('/users/U-BO', json={'active': False})
    set_clock(client, '2027-02-03T07:59')
    assert run_job(client, 'anonymize-old-data') == []          # one minute short of 30 days after deactivation
    set_clock(client, '2027-02-03T08:00')
    assert run_job(client, 'anonymize-old-data') == ['U-BO']
    assert fran.get(f"/bookings/{created['id']}").json()['organizerAlias'] == 'Former user'
    set_clock(client, '2028-01-29T09:00')
    assert run_job(client, 'anonymize-old-data') == [created['id']]
    old = fran.get(f"/bookings/{created['id']}").json()
    assert (old['title'], old['attendees']) == ('Anonymized booking', [])
    assert run_job(client, 'anonymize-old-data') == []


def test_br22_leaving_an_offer_passes_it_on(client, ada, bo, cy):
    taken = ada.post('/bookings', json=booking()).json()
    first = bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    again = bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'})
    assert again.status_code == 200 and again.json()['id'] == first['id']
    second = cy.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    ada.post(f"/bookings/{taken['id']}/cancel")
    assert_error(cy.delete(f"/waitlist/{first['id']}"), 403, 'FORBIDDEN')
    assert bo.delete(f"/waitlist/{first['id']}").json()['status'] == 'left'
    assert cy.get('/me/waitlist').json()['entries'][0]['id'] == second['id']
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'offered'
    assert_error(bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': '2027-01-09', 'start': '10:00', 'end': '11:00'}), 422, 'SLOT_NOT_BOOKABLE')


def test_br22_leaving_the_waitlist_before_an_offer_passes_the_next_offer_on(client, ada, bo, cy):
    # waiting -> left: the state-transition coverage showed no test made that change.
    taken = ada.post('/bookings', json=booking()).json()
    first = bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    second = cy.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}).json()
    assert_error(cy.delete(f"/waitlist/{first['id']}"), 403, 'FORBIDDEN')                   # only your own entry
    left = bo.delete(f"/waitlist/{first['id']}")
    assert left.status_code == 200 and left.json()['status'] == 'left'
    assert bo.delete(f"/waitlist/{first['id']}").json()['status'] == 'left'                 # leaving twice is harmless
    ada.post(f"/bookings/{taken['id']}/cancel")
    assert bo.get('/me/waitlist').json()['entries'][0]['status'] == 'left'
    assert cy.get('/me/waitlist').json()['entries'][0]['status'] == 'offered'
    assert outbox(client, recipient='bo', type='WAITLIST_OFFER') == []
    assert len(outbox(client, recipient='cy', type='WAITLIST_OFFER')) == 1
