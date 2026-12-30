"""Who reads a private booking, by every way there is to read one: BR-17, AUTH-03, AUTH-06, AUTH-08, CAL-05, SEC-API1. Expected
values come from REQUIREMENTS.md. The rows come from the second review by three agents (VETTING.md, 2026-12-30)."""
import pytest

from .conftest import MONDAY, assert_error, booking, set_clock
from .test_measured_gaps_3 import ok

SECRET = 'Job interview'
WEEKLY = {'recurrence': {'frequency': 'weekly', 'weekdays': [1], 'count': 2}, 'mode': 'all_or_nothing'}


def everything(who, held):
    """All a person gets to read about a booking, as one text: itself, its history, its file, its series, lists and schedules."""
    paths = [f"/bookings/{held['id']}", f"/bookings/{held['id']}/history", f"/bookings/{held['id']}/calendar.ics", '/bookings', '/bookings?mine=true',
             f"/bookings?q={SECRET.split()[1]}", f"/buildings/B-HQ/schedule?date={held['date']}", f"/rooms/{held['roomId']}/week?date={held['date']}"]
    if held['seriesId']:
        paths.append(f"/series/{held['seriesId']}")
    answers = [who.get(p) for p in paths]
    assert {a.status_code for a in answers} <= {200, 403}, [a.url for a in answers]          # a mistyped path would prove nothing
    return '\n'.join(a.text for a in answers)


@pytest.mark.parametrize('series', [False, True])
def test_br17_a_private_booking_is_read_by_those_it_concerns_and_nobody_else(ada, bo, cy, fran, aud, series):
    body = booking(title=SECRET, private=True, attendeeCount=2)
    held = ok(ada.post('/series', json=body | WEEKLY))['bookings'][0] if series else ok(ada.post('/bookings', json=body))
    assert [SECRET in everything(who, held) for who in (ada, cy, fran, aud, bo)] == [True, True, True, True, False]


def test_auth03_an_assistant_reads_and_changes_nothing_of_somebody_who_did_not_choose_them(client, bo, cy):
    """Cy has the role assistant and acts for Ada, not for Bo."""
    held = ok(bo.post('/bookings', json=booking(title=SECRET, private=True, date=MONDAY, start='09:00', end='11:00')))
    assert SECRET not in everything(cy, held)
    assert_error(cy.patch(f"/bookings/{held['id']}", json={'title': 'Mine'}), 403, 'FORBIDDEN')
    assert_error(cy.post(f"/bookings/{held['id']}/cancel"), 403, 'FORBIDDEN')
    set_clock(client, f'{MONDAY}T09:20')
    assert_error(cy.post(f"/bookings/{held['id']}/end"), 403, 'FORBIDDEN')
    assert ok(bo.get(f"/bookings/{held['id']}")) | {'started': None, 'checkInOpen': None} == held | {'started': None, 'checkInOpen': None}


@pytest.mark.parametrize('who, change', [('U-ADA', {'delegates': []}), ('U-CY', {'role': 'employee'})])
def test_auth06_br17_when_the_right_ends_so_does_reading_her_private_bookings(ada, cy, fran, who, change):
    held = ok(ada.post('/bookings', json=booking(title=SECRET, private=True)))
    assert SECRET in everything(cy, held)
    ok(fran.patch(f'/users/{who}', json=change))
    assert SECRET not in everything(cy, held)


@pytest.mark.parametrize('params', [{}, {'format': 'csv'}])
def test_br17_auth08_the_audit_log_keeps_a_title_from_a_private_time_hidden_after_the_booking_is_public(ada, bo, fran, params):
    held = ok(ada.post('/bookings', json=booking(title=SECRET, private=True)))
    ok(ada.patch(f"/bookings/{held['id']}", json={'private': False, 'title': 'Open day'}))
    ok(ada.post('/series', json=booking(title=f'{SECRET} again', roomId='R-CEDAR', private=True, requestKey='S') | WEEKLY))
    ok(fran.patch('/users/U-BO', json={'permissions': ['audit']}))
    text = bo.get('/audit', params=params).text
    assert 'Open day' in text and 'SERIES_CREATED' in text and SECRET not in text
    assert SECRET in fran.get('/audit', params=params).text


def test_br17_somebody_invited_later_does_not_read_what_a_private_booking_was_called_before(ada, bo):
    held = ok(ada.post('/bookings', json=booking(title=SECRET, private=True)))
    ok(ada.patch(f"/bookings/{held['id']}", json={'title': 'Team lunch', 'attendees': ['U-BO']}))
    text = bo.get(f"/bookings/{held['id']}/history").text
    assert 'Team lunch' in text and SECRET not in text


@pytest.mark.parametrize('decision', ['approve', 'reject'])
def test_auth08_br17_the_approvals_permission_opens_private_titles_only_while_they_wait(ada, bo, fran, decision):
    """E-62: a new approver could read, in the audit log and the history, what every decided booking had been called."""
    held = ok(ada.post('/bookings', json=booking(title=SECRET, private=True, roomId='R-EMBER', attendeeCount=14)))
    ok(fran.patch('/users/U-BO', json={'permissions': ['approvals', 'audit']}))
    log = [lambda: bo.get('/audit').text, lambda: bo.get('/audit', params={'format': 'csv'}).text]
    assert [SECRET in read() for read in [*log, lambda: everything(bo, held)]] == [True] * 3
    ok(fran.post(f"/bookings/{held['id']}/{decision}", json={'reason': 'Taken'} if decision == 'reject' else None))
    assert [SECRET in read() for read in [*log, lambda: everything(bo, held)]] == [False] * 3
    if decision == 'approve':
        ok(ada.patch(f"/bookings/{held['id']}", json={'private': False, 'title': 'Open day'}))
        history = bo.get(f"/bookings/{held['id']}/history").text
        assert 'Open day' in history and SECRET not in history
