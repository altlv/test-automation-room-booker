"""Acting for somebody else: BR-14, BR-17, BR-18, BR-24, AUTH-03, CHK-03, NOTIF-01, AUD-01. Expected values come from
REQUIREMENTS.md. Most rows come from the first review by three agents (VETTING.md, 2026-12-30): what they found is
E-51 to E-58 in EXPLORATORY.md. The pages' side is e2e/tests/book-for-others.spec.ts."""
import sqlite3

import pytest

from .conftest import MONDAY, TUESDAY, assert_error, booking, outbox, run_job, set_clock
from .test_measured_gaps_3 import logged, ok

SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}
WEEKLY = {'recurrence': {'frequency': 'weekly', 'weekdays': [1], 'count': 3}, 'mode': 'all_or_nothing'}


def told(client, who, kind=None):
    return [m for m in outbox(client) if m['recipientId'] == who and (kind is None or m['type'] == kind)]


# ---------- the booking belongs to the person chosen (BR-14, BR-24, REC-04) ----------
@pytest.mark.parametrize('who, for_whom, made_by', [('cy', 'U-ADA', 'U-CY'), ('fran', 'U-BO', 'U-FRAN')])
def test_br14_rec04_a_series_for_someone_is_theirs_on_every_date(as_user, who, for_whom, made_by):
    made = ok(as_user(who).post('/series', json=booking(requestKey='S', organizerId=for_whom) | WEEKLY))
    assert [(b['organizerId'], b['createdBy']) for b in made['bookings']] == [(for_whom, made_by)] * 3
    assert (made['series']['organizerId'], made['series']['createdBy']) == (for_whom, made_by)


def test_br14_an_employee_cannot_fill_someone_elses_calendar_with_a_series(bo, fran):
    assert_error(bo.post('/series', json=booking(requestKey='S', organizerId='U-ADA') | WEEKLY), 403, 'FORBIDDEN')
    assert ok(fran.get('/bookings', params={'date': TUESDAY}))['bookings'] == []


def test_br14_an_admin_books_for_anyone_and_the_booking_says_who_made_it(fran):
    made = ok(fran.post('/bookings', json=booking(organizerId='U-BO')))
    assert (made['organizerId'], made['createdBy'], made['createdByName']) == ('U-BO', 'U-FRAN', 'Fran Duval')


@pytest.mark.parametrize('path, extra', [('/bookings', {}), ('/series', WEEKLY)])
@pytest.mark.parametrize('organizer, status, code', [(['x'], 400, 'VALIDATION_ERROR'), ('U-NOPE', 422, 'UNKNOWN_USER'), ('U-AUD', 422, 'UNKNOWN_USER')])
def test_br14_api01_an_organizer_who_cannot_book_is_a_clear_refusal(fran, path, extra, organizer, status, code):
    """E-57, E-58: an auditor never books (matrix in 3.1), and a malformed ID is the caller's mistake, not an outage."""
    assert_error(fran.post(path, json=booking(requestKey='S', organizerId=organizer) | extra), status, code)
    assert ok(fran.get('/bookings', params={'date': TUESDAY}))['bookings'] == []


# ---------- a delegate acts on what they did not make themself (AUTH-03, CHK-03) ----------
@pytest.mark.parametrize('who, status', [('cy', 200), ('fran', 200), ('bo', 403)])
def test_auth03_cancelling_adas_own_booking(ada, as_user, who, status):
    held = ok(ada.post('/bookings', json=booking()))
    assert as_user(who).post(f"/bookings/{held['id']}/cancel").status_code == status
    assert ok(ada.get(f"/bookings/{held['id']}"))['status'] == ('cancelled' if status == 200 else 'active')


@pytest.mark.parametrize('who, status', [('cy', 200), ('fran', 200), ('bo', 403)])
def test_chk03_ending_adas_running_meeting(client, ada, as_user, who, status):
    held = ok(ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='11:00')))
    set_clock(client, '2027-01-04T09:20')
    assert as_user(who).post(f"/bookings/{held['id']}/end").status_code == status
    assert ok(ada.get(f"/bookings/{held['id']}"))['end'] == ('09:30' if status == 200 else '11:00')


def test_chk01_a_delegate_is_the_first_to_check_in(client, ada, cy):
    held = ok(ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='10:00')))
    set_clock(client, '2027-01-04T09:00')
    assert ok(cy.post(f"/bookings/{held['id']}/check-in"))['status'] == 'checked_in'
    assert run_job(client, 'release-no-shows') == []


def test_auth07_an_assistant_who_left_and_came_back_cannot_book_for_ada(client, fran):
    ok(fran.patch('/users/U-CY', json={'active': False}))
    ok(fran.patch('/users/U-CY', json={'active': True}))
    token = ok(client.post('/api/v1/test/session', json={'username': 'cy'}))['apiToken']
    client.cookies.clear()
    answer = client.post('/api/v1/bookings', json=booking(organizerId='U-ADA'), headers={'Authorization': f'Bearer {token}'})
    assert_error(answer, 403, 'FORBIDDEN')


# ---------- the person hears of it, and who did it (NOTIF-01, BR-24) ----------
def test_notif01_br24_ada_is_told_what_cy_does_for_her_and_that_it_was_cy(client, ada, cy):
    """E-55: the messages about a new and a changed booking did not say who had acted."""
    made = ok(cy.post('/bookings', json=booking(organizerId='U-ADA')))
    ok(cy.patch(f"/bookings/{made['id']}", json={'start': '12:00', 'end': '13:00'}))
    ok(cy.post(f"/bookings/{made['id']}/cancel"))
    assert sorted(m['type'] for m in told(client, 'U-ADA')) == ['BOOKING_CANCELLED', 'BOOKING_CHANGED', 'BOOKING_CREATED']
    assert all('Cy Okafor' in m['body'] for m in told(client, 'U-ADA')), told(client, 'U-ADA')
    assert told(client, 'U-CY') == []


def test_notif01_a_booking_ada_makes_herself_names_nobody_else(client, ada):
    ok(ada.post('/bookings', json=booking()))
    [message] = told(client, 'U-ADA')
    assert 'Booked by' not in message['body']


@pytest.mark.parametrize('who, tells_ada', [('cy', True), ('ada', False)])
def test_chk03_notif01_the_organizer_is_told_when_somebody_else_ends_the_meeting(client, ada, as_user, who, tells_ada):
    held = ok(ada.post('/bookings', json=booking(date=MONDAY, start='09:00', end='11:00')))
    set_clock(client, '2027-01-04T09:20')
    ok(as_user(who).post(f"/bookings/{held['id']}/end"))
    bodies = [m['body'] for m in told(client, 'U-ADA', 'BOOKING_CHANGED')]
    assert [('Cy Okafor' in b, '09:30' in b) for b in bodies] == ([(True, True)] if tells_ada else [])


# ---------- the audit log says who acted, and for whom (AUD-01) ----------
def test_aud01_what_cy_does_for_ada_is_logged_as_cys_and_for_ada(cy, fran):
    """E-55: the log named Cy, but not for whom."""
    made = ok(cy.post('/bookings', json=booking(organizerId='U-ADA')))
    ok(cy.patch(f"/bookings/{made['id']}", json={'title': 'New'}))
    ok(cy.post(f"/bookings/{made['id']}/cancel"))
    ok(cy.post('/series', json=booking(requestKey='S', organizerId='U-ADA') | WEEKLY))
    for action in ('BOOKING_CREATED', 'BOOKING_UPDATED', 'BOOKING_CANCELLED', 'SERIES_CREATED'):
        lines = logged(fran, action)
        assert lines and {(e['actor'], e['after']['organizerId']) for e in lines} == {('U-CY', 'U-ADA')}, action


# ---------- delegation itself (AUTH-06, AUD-01) ----------
def test_auth06_ada_and_the_assistant_are_told_when_somebody_may_book_for_her_and_when_that_ends(client, fran):
    """E-53: somebody could be let into Ada's private bookings without her hearing of it."""
    ok(fran.patch('/users/U-BO', json={'role': 'assistant'}))
    for delegates in (['U-CY', 'U-BO'], ['U-CY']):
        before = len(told(client, 'U-ADA', 'DELEGATION_CHANGED')), len(told(client, 'U-BO', 'DELEGATION_CHANGED'))
        ok(fran.patch('/users/U-ADA', json={'delegates': delegates}))
        adas, bos = told(client, 'U-ADA', 'DELEGATION_CHANGED'), told(client, 'U-BO', 'DELEGATION_CHANGED')
        assert (len(adas), len(bos)) == (before[0] + 1, before[1] + 1)
    assert told(client, 'U-CY', 'DELEGATION_CHANGED') == []           # nothing changed for Cy
    texts = {m['body'] for m in told(client, 'U-ADA', 'DELEGATION_CHANGED')}
    assert texts == {'Fran Duval changed who may act for you. Bo Marsh may now book, change and cancel for you, and read your private bookings.',
                     'Fran Duval changed who may act for you. Bo Marsh may no longer book, change and cancel for you.'}


def test_aud01_giving_ada_an_assistant_is_logged_with_before_and_after(fran):
    ok(fran.patch('/users/U-BO', json={'role': 'assistant'}))
    ok(fran.patch('/users/U-ADA', json={'delegates': ['U-BO']}))
    [line] = [e for e in logged(fran, 'USER_UPDATED') if e['entityId'] == 'U-ADA']
    assert (line['actor'], line['entityId']) == ('U-FRAN', 'U-ADA')
    assert [[d['id'] for d in line[k]['delegates']] for k in ('before', 'after')] == [['U-CY'], ['U-BO']]


@pytest.mark.parametrize('role', ['employee', 'admin', 'auditor'])
def test_auth06_only_somebody_with_the_role_assistant_can_be_chosen_to_book_for_ada(fran, role):
    ok(fran.patch('/users/U-BO', json={'role': role}))
    assert_error(fran.patch('/users/U-ADA', json={'delegates': ['U-CY', 'U-BO']}), 400, 'VALIDATION_ERROR')
    [ada] = [u for u in ok(fran.get('/users'))['users'] if u['id'] == 'U-ADA']
    assert [d['id'] for d in ada['delegates']] == ['U-CY']


def test_auth06_an_assistant_who_becomes_an_employee_no_longer_books_for_ada_and_both_are_told(client, cy, fran):
    ok(fran.patch('/users/U-CY', json={'role': 'employee'}))
    assert_error(cy.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')
    assert [m['body'] for m in told(client, 'U-ADA', 'DELEGATION_CHANGED')] == [
        'Fran Duval changed who may act for you. Cy Okafor may no longer book, change and cancel for you.']
    assert len(told(client, 'U-CY', 'DELEGATION_CHANGED')) == 1
    ok(fran.patch('/users/U-CY', json={'role': 'assistant'}))                  # the role alone does not bring the right back
    assert_error(cy.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')


def test_auth06_a_choice_from_before_the_role_was_needed_no_longer_counts(settings, bo):
    """Until 2026-12-30 an employee could be chosen, so older data may still say that Bo books for Ada."""
    with sqlite3.connect(settings.db_path) as connection:
        connection.execute("INSERT INTO delegations VALUES ('U-ADA', 'U-BO')")
    assert_error(bo.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')
    assert ok(bo.get('/auth/me'))['user']['delegators'] == []


def test_auth09_nobody_can_be_chosen_to_book_for_an_auditor(client, fran):
    """E-63: it was accepted, and both were told that Cy may book for Aud, which was then refused."""
    assert_error(fran.patch('/users/U-AUD', json={'delegates': ['U-CY']}), 400, 'VALIDATION_ERROR')
    assert_error(fran.patch('/users/U-BO', json={'role': 'auditor', 'delegates': ['U-CY']}), 400, 'VALIDATION_ERROR')
    assert told(client, 'U-CY', 'DELEGATION_CHANGED') == []


def test_auth09_who_becomes_an_auditor_no_longer_has_an_assistant_and_both_are_told(client, fran):
    changed = ok(fran.patch('/users/U-ADA', json={'role': 'auditor'}))
    assert changed['delegates'] == []
    [cy] = [u for u in ok(fran.get('/users'))['users'] if u['id'] == 'U-CY']
    assert cy['delegators'] == []
    assert [len(told(client, who, 'DELEGATION_CHANGED')) for who in ('U-ADA', 'U-CY')] == [1, 1]


# ---------- a private title stays private (BR-17, AUTH-03) ----------
def test_br17_auth08_the_audit_permission_does_not_open_private_bookings(ada, bo, cy, fran, aud):
    """Admins and auditors read private titles in the audit log; an employee who may read the log does not."""
    held = ok(ada.post('/bookings', json=booking(title='Job interview', private=True, attendees=['U-CY'])))
    ok(ada.post('/bookings', json=booking(title='Open day', roomId='R-CEDAR', requestKey='K2')))
    ok(ada.post(f"/bookings/{held['id']}/cancel", json={'reason': 'Candidate withdrew'}))
    ok(fran.patch('/users/U-BO', json={'permissions': ['audit']}))
    for who, reads in ((bo, False), (fran, True), (aud, True)):
        log = who.get('/audit', params={'entity': 'booking'}).text, who.get('/audit', params={'entity': 'booking', 'format': 'csv'}).text
        for text in log:
            assert 'Open day' in text
            assert [secret in text for secret in ('Job interview', 'U-CY', 'Candidate withdrew')] == [reads] * 3
    [line] = [e for e in logged(bo, 'BOOKING_CANCELLED') if e['entityId'] == held['id']]
    assert (line['actor'], line['after']['status'], line['after']['roomId']) == ('U-ADA', 'cancelled', 'R-BOREAL')   # the rest stays readable


def test_br17_auth08_someone_with_the_audit_permission_still_reads_their_own_private_bookings(bo, fran):
    ok(bo.post('/bookings', json=booking(title='Dentist', private=True)))
    ok(fran.patch('/users/U-BO', json={'permissions': ['audit']}))
    [line] = logged(bo, 'BOOKING_CREATED')
    assert line['after']['title'] == 'Dentist'


def test_br17_cal06_making_a_booking_public_does_not_publish_what_it_was_called_before(ada, bo, cy):
    """E-51."""
    held = ok(ada.post('/bookings', json=booking(title='Oncology', private=True, attendees=['U-FRAN'])))
    ok(ada.patch(f"/bookings/{held['id']}", json={'title': 'Blocked', 'private': False, 'attendees': []}))
    seen = ok(bo.get(f"/bookings/{held['id']}/history"))
    assert 'Oncology' not in str(seen) and 'U-FRAN' not in str(seen)
    assert [e['action'] for e in seen['entries']] == ['BOOKING_CREATED', 'BOOKING_UPDATED']         # that it changed is no secret
    assert seen['entries'][1]['after']['title'] == 'Blocked'
    for insider in (ada, cy):
        assert ok(insider.get(f"/bookings/{held['id']}/history"))['entries'][0]['after']['title'] == 'Oncology'


def test_br17_notif01_whoever_is_taken_off_a_meeting_is_told_that_and_not_its_new_private_title(client, ada, bo):
    """E-52."""
    held = ok(ada.post('/bookings', json=booking(title='Weekly chat', attendees=['U-BO'])))
    ok(ada.patch(f"/bookings/{held['id']}", json={'title': 'Reorganisation', 'private': True, 'attendees': []}))
    assert 'title' not in ok(bo.get(f"/bookings/{held['id']}"))
    [last] = told(client, 'U-BO', 'BOOKING_CHANGED')
    assert 'Reorganisation' not in last['subject'] + last['body']
    assert 'Weekly chat' in last['body'] and 'no longer invited' in last['body']


# ---------- approval cannot be walked round (BR-18) ----------
@pytest.mark.parametrize('people, status', [(12, 'active'), (13, 'pending')])
def test_br18_raising_a_booking_above_twelve_people_needs_approval_like_a_new_one(client, ada, people, status):
    """E-54."""
    held = ok(ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=5)))
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'attendeeCount': people}))['status'] == status
    assert len(told(client, 'U-FRAN', 'BOOKING_PENDING')) == (status == 'pending')


def test_br18_an_approved_large_booking_stays_approved_when_only_the_number_changes(ada, fran):
    held = ok(ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14)))
    ok(fran.post(f"/bookings/{held['id']}/approve"))
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'attendeeCount': 15}))['status'] == 'active'


# ---------- the waitlist, for somebody else (BR-22, BR-25) ----------
def test_br22_br25_cy_claims_the_offer_he_asked_for_in_adas_name_and_the_booking_is_hers(client, bo, cy):
    taken = ok(bo.post('/bookings', json=booking()))
    entry = ok(cy.post('/waitlist', json=SLOT | {'userId': 'U-ADA'}))
    ok(bo.post(f"/bookings/{taken['id']}/cancel"))
    assert len(told(client, 'U-ADA', 'WAITLIST_OFFER')) == 1
    assert [[e['id'] for e in ok(who.get('/me/waitlist'))['entries']] for who in (cy, bo)] == [[entry['id']], []]
    made = ok(cy.post(f"/waitlist/{entry['id']}/claim", json={'title': 'Hers', 'attendeeCount': 2, 'requestKey': 'C'}))
    assert (made['organizerId'], made['createdBy']) == ('U-ADA', 'U-CY')


def test_srch08_a_booking_is_found_by_who_made_it(cy, fran):
    made = ok(cy.post('/bookings', json=booking(organizerId='U-ADA')))
    assert [b['id'] for b in ok(fran.get('/bookings', params={'q': 'okafor'}))['bookings']] == [made['id']]
