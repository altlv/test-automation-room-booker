"""What the third review found about who gets which room (VETTING.md, EXPLORATORY.md E-67 to E-74). Each test failed before
the fix. Expected values come from REQUIREMENTS.md."""
import pytest

from .conftest import TUESDAY, assert_error, booking, outbox, set_clock

KILN = '/rooms/R-KILN'


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def book(user, **values):
    return ok(user.post('/bookings', json=booking(**values)))


def wait(user, start, end, room='R-MILL', **more):
    return user.post('/waitlist', json={'roomId': room, 'date': TUESDAY, 'start': start, 'end': end} | more)


def entries(user):
    return [(e['userId'], e['status']) for e in ok(user.get('/waitlist'))['entries']]


@pytest.mark.parametrize('decision, body', [('approve', None), ('reject', {'reason': 'No'})])
def test_br19_a_decision_on_a_request_that_changed_meanwhile_is_refused(ada, fran, decision, body):
    seen = book(ada, roomId='R-AURORA', attendeeCount=2)
    ok(ada.patch(f"/bookings/{seen['id']}", json={'start': '08:00', 'end': '20:00', 'attendeeCount': 16}))
    answer = fran.post(f"/bookings/{seen['id']}/{decision}", json=body, headers={'If-Match': f'"{seen["version"]}"'})
    assert_error(answer, 412, 'PRECONDITION_FAILED')
    now = ok(fran.get(f"/bookings/{seen['id']}"))
    assert now['status'] == 'pending'
    done = ok(fran.post(f"/bookings/{seen['id']}/{decision}", json=body, headers={'If-Match': f'"{now["version"]}"'}))
    assert done['status'] == ('active' if decision == 'approve' else 'rejected')


def test_br18_a_booking_nobody_approved_needs_approval_to_grow_after_the_limit_was_lowered(bo, fran):
    held = book(bo, roomId='R-EMBER', attendeeCount=10)
    ok(fran.patch('/settings', json={'approvalAbove': 8}))
    assert ok(bo.patch(f"/bookings/{held['id']}", json={'attendeeCount': 9}))['status'] == 'active'        # smaller: nothing new to approve
    assert ok(bo.patch(f"/bookings/{held['id']}", json={'attendeeCount': 20}))['status'] == 'pending'


def test_room07_conf01_a_rooms_own_limit_survives_a_shorter_general_limit(fran):
    assert ok(fran.get(KILN))['policies']['maxDurationMinutes'] == 120
    ok(fran.patch('/settings', json={'maxDurationMinutes': 60}))
    ok(fran.patch(KILN, json={'notes': 'New chairs'}))
    ok(fran.patch(KILN, json={'policies': {'requiresApproval': True}}))
    assert ok(fran.get(KILN))['policies']['maxDurationMinutes'] == 60
    ok(fran.patch('/settings', json={'maxDurationMinutes': None}))
    assert ok(fran.get(KILN))['policies']['maxDurationMinutes'] == 120


def test_br26_an_offer_skips_who_cannot_book_it_and_goes_to_the_next_in_line(client, ada, bo, cy, fran):
    held = book(ada, roomId='R-MILL', start='10:00', end='16:00')
    ok(wait(bo, '10:00', '16:00'))
    ok(wait(cy, '10:00', '11:00'))
    ok(fran.patch('/rooms/R-MILL', json={'policies': {'maxDurationMinutes': 120}}))
    ok(ada.post(f"/bookings/{held['id']}/cancel"))
    assert entries(fran) == [('U-BO', 'waiting'), ('U-CY', 'offered')]
    assert outbox(client, recipient='U-BO', type='WAITLIST_OFFER') == []


def test_br26_br15_no_offer_to_somebody_who_has_no_bookings_left(ada, bo, cy, fran):
    ok(fran.patch('/settings', json={'quotaActiveBookings': 1}))
    held = book(ada, roomId='R-MILL')
    ok(wait(bo, '10:00', '11:00'))
    ok(wait(cy, '10:00', '11:00'))
    book(bo, roomId='R-CEDAR', requestKey='B')
    ok(ada.post(f"/bookings/{held['id']}/cancel"))
    assert entries(fran) == [('U-BO', 'waiting'), ('U-CY', 'offered')]


def test_br26_auth06_who_becomes_an_auditor_leaves_the_waitlist_and_the_next_in_line_is_offered(ada, bo, cy, fran):
    held = book(ada, roomId='R-MILL')
    ok(wait(bo, '10:00', '11:00'))
    ok(wait(cy, '10:00', '11:00'))
    ok(ada.post(f"/bookings/{held['id']}/cancel"))
    assert entries(fran) == [('U-BO', 'offered'), ('U-CY', 'waiting')]
    ok(fran.patch('/users/U-BO', json={'role': 'auditor'}))
    assert entries(fran) == [('U-BO', 'left'), ('U-CY', 'offered')]


def test_srch02_room07_a_room_is_not_free_for_longer_than_it_can_be_booked(ada):
    def kiln(start, end, **more):
        rooms = ok(ada.get('/rooms', params={'date': TUESDAY, 'start': start, 'end': end} | more))['rooms']
        return [(r['available'], r['unavailableReason']) for r in rooms if r['id'] == 'R-KILN']
    assert kiln('10:00', '12:00') == [(True, None)]
    assert kiln('10:00', '12:15') == [(False, 'too-long')]
    assert kiln('10:00', '12:15', onlyAvailable='true') == []


def test_br26_nobody_waits_for_a_slot_that_is_partly_their_own(ada, bo, fran):
    book(ada, roomId='R-MILL', start='10:00', end='11:00')
    assert_error(wait(ada, '10:00', '12:00'), 409, 'ALREADY_YOURS')
    book(bo, roomId='R-MILL', start='11:00', end='12:00', requestKey='B')
    assert_error(wait(bo, '10:00', '12:00'), 409, 'ALREADY_YOURS')            # the first clash is Ada's
    assert entries(fran) == []
    ok(wait(ada, '11:00', '12:00'))


def test_br26_nobody_waits_for_a_slot_that_is_partly_under_maintenance(ada, bo, fran):
    book(ada, roomId='R-MILL', start='10:00', end='11:00')
    ok(fran.post('/rooms/R-MILL/maintenance', json={'date': TUESDAY, 'start': '11:00', 'end': '12:00', 'reason': 'Paint'}))
    assert_error(wait(bo, '10:00', '12:00'), 422, 'SLOT_NOT_BOOKABLE')
    ok(wait(bo, '10:00', '11:00'))


def test_aud01_the_log_says_who_was_offered_a_room_and_whose_offer_ran_out(client, ada, bo, fran):
    held = book(ada, roomId='R-MILL')
    entry = ok(wait(bo, '10:00', '11:00'))
    ok(ada.post(f"/bookings/{held['id']}/cancel"))
    set_clock(client, '2027-01-04T08:31')
    assert client.post('/api/v1/test/jobs/expire-waitlist-offers/run').json()['changed'] == [entry['id']]
    lines = [e for e in ok(fran.get('/audit', params={'entity': 'waitlist'}))['entries'] if e['entityId'] == entry['id']]
    assert [(e['action'], e['actor'], e['before'] and e['before']['status'], e['after']['status']) for e in lines] == [
        ('WAITLIST_JOINED', 'U-BO', None, 'waiting'), ('WAITLIST_OFFERED', 'system', 'waiting', 'offered'),
        ('WAITLIST_OFFER_EXPIRED', 'system', 'offered', 'expired')]
    assert lines[-1]['after']['userId'] == 'U-BO'
