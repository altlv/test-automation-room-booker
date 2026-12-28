"""AUTH-09: looking after accounts, and facility admins above all."""
import pytest

from booking.model import Actor, OF_ROLE
from booking.users import UserService
from booking.db import Store
from booking.errors import AppError

from .conftest import assert_error, booking, outbox, set_clock


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def account(fran, user='U-ADA'):
    return next(u for u in ok(fran.get('/users'))['users'] if u['id'] == user)


def sign_in(client, username='ada', password='ada-demo-pass'):
    client.cookies.clear()
    answer = client.post('/api/v1/auth/login', json={'username': username, 'password': password})
    client.cookies.clear()          # the tokens of the other tests' users must not mix with this session
    return answer.status_code


# ---------- facility admins ----------
def test_auth09_an_admin_makes_another_admin_who_can_then_do_everything_and_ends_it_again(bo, fran):
    assert_error(bo.get('/users'), 403, 'FORBIDDEN')
    ok(fran.patch('/users/U-BO', json={'role': 'admin'}))
    assert ok(bo.patch('/users/U-CY', json={'permissions': ['rooms']}))['permissions'] == ['rooms']
    ok(fran.patch('/users/U-BO', json={'role': 'employee'}))
    assert_error(bo.get('/users'), 403, 'FORBIDDEN')


def test_auth09_a_new_account_can_be_an_admin(client, fran):
    ok(fran.post('/users', json={'username': 'dee', 'displayName': 'Dee', 'role': 'admin', 'password': 'dee-demo-pass'}))
    assert sign_in(client, 'dee', 'dee-demo-pass') == 200


@pytest.mark.parametrize('body, code', [({'role': 'employee'}, 'CANNOT_DEMOTE_SELF'), ({'active': False}, 'CANNOT_DEACTIVATE_SELF')])
def test_auth09_nobody_removes_themself_even_when_there_is_another_admin(fran, body, code):
    ok(fran.patch('/users/U-BO', json={'role': 'admin'}))
    assert_error(fran.patch('/users/U-FRAN', json=body), 409, code)


@pytest.mark.parametrize('body', [{'role': 'employee'}, {'active': False}])
def test_auth09_two_admins_removing_each_other_at_once_leave_one(settings, client, fran, body):
    """Both requests were let in while both were admins; the second must still not remove the last one."""
    ok(fran.patch('/users/U-BO', json={'role': 'admin'}))
    service = UserService(Store(settings), settings)
    first, second = (Actor(i, i, i, 'admin', permissions=OF_ROLE['admin']) for i in ('U-FRAN', 'U-BO'))
    service.update_user(first, 'U-BO', body)
    with pytest.raises(AppError) as refused:
        service.update_user(second, 'U-FRAN', body)
    assert (refused.value.status, refused.value.code) == (409, 'LAST_ADMIN')
    assert (account(fran, 'U-FRAN')['role'], account(fran, 'U-FRAN')['active']) == ('admin', True)


# ---------- a new password ----------
def test_auth09_a_password_reset_locks_out_whoever_knew_the_old_one(client, ada, fran):
    named = ok(ada.post('/me/tokens', json={'name': 'script'}))
    key = {'Authorization': f"Bearer {named['token']}"}
    client.cookies.clear()
    session = client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'})
    cookie = dict(session.cookies)
    client.cookies.clear()
    assert client.get('/api/v1/bookings', headers=key).status_code == client.get('/api/v1/bookings', cookies=cookie).status_code == 200
    ok(fran.patch('/users/U-ADA', json={'password': 'quite-new-pass'}))
    client.cookies.clear()
    assert client.get('/api/v1/bookings', headers=key).status_code == client.get('/api/v1/bookings', cookies=cookie).status_code == 401
    assert (sign_in(client), sign_in(client, password='quite-new-pass')) == (401, 200)
    [told] = outbox(client, type='PASSWORD_RESET')
    assert told['recipientId'] == 'U-ADA' and 'Fran Duval gave you a new password' in told['body'] and 'quite-new-pass' not in str(told)
    [entry] = [e for e in ok(fran.get('/audit', params={'entity': 'user'}))['entries'] if e['action'] == 'USER_UPDATED']
    assert entry['after']['passwordReset'] is True and named['id'] in entry['after']['revokedTokens'] and 'quite-new-pass' not in str(entry)


def test_auth09_a_password_that_is_refused_ends_nothing(ada, fran):
    assert_error(fran.patch('/users/U-ADA', json={'password': 'short'}), 400, 'VALIDATION_ERROR')
    ok(ada.get('/bookings'))


def test_auth09_a_locked_account_is_shown_and_opened_by_a_new_password(client, fran):
    assert account(fran)['lockedUntil'] is None
    for n in range(5):
        assert account(fran)['lockedUntil'] is None, n
        sign_in(client, password='wrong-password')
    assert account(fran)['lockedUntil'] == '2027-01-04T07:15:00+00:00'          # 15 minutes from 08:00 in Berlin
    assert sign_in(client) == 423
    ok(fran.patch('/users/U-ADA', json={'password': 'quite-new-pass'}))
    assert account(fran)['lockedUntil'] is None and sign_in(client, password='quite-new-pass') == 200


def test_auth09_the_lock_is_gone_from_the_list_when_it_has_passed(client, fran):
    for _ in range(5):
        sign_in(client, password='wrong-password')
    set_clock(client, '2027-01-04T08:15')
    assert account(fran)['lockedUntil'] is None and sign_in(client) == 200


def test_auth09_the_last_sign_in_is_kept_and_only_admins_see_it(client, settings, ada, fran):
    assert account(fran)['lastSignInAt'] is None
    sign_in(client)
    settings.clock.advance(60)
    sign_in(client, password='wrong-password')          # a failed one does not count
    assert account(fran)['lastSignInAt'] == '2027-01-04T07:00:00+00:00'
    assert {'lastSignInAt', 'lockedUntil'}.isdisjoint(ok(ada.get('/auth/me'))['user'])


# ---------- who may book for somebody ----------
def test_auth09_an_auditor_books_for_nobody(cy, fran):
    assert_error(fran.patch('/users/U-ADA', json={'delegates': ['U-AUD']}), 400, 'VALIDATION_ERROR')
    assert [d['id'] for d in account(fran)['delegates']] == ['U-CY']
    ok(fran.patch('/users/U-CY', json={'role': 'auditor'}))
    assert account(fran)['delegates'] == []          # an assistant who becomes an auditor stops being one
    ok(fran.patch('/users/U-CY', json={'role': 'assistant'}))
    assert_error(cy.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')


def test_auth09_booking_for_somebody_is_not_a_permission_to_manage(cy, fran):
    ok(fran.patch('/users/U-BO', json={'delegates': ['U-CY']}))
    assert ok(cy.post('/bookings', json=booking(organizerId='U-BO')))['organizerId'] == 'U-BO'
    assert ok(cy.get('/auth/me'))['user']['permissions'] == []
    assert_error(cy.get('/users'), 403, 'FORBIDDEN')
