"""Accounts and access AUTH-01..06 and the permission matrix."""
import pytest

from .conftest import Api, assert_error, booking, set_clock


def login(client, username, password):
    return client.post('/api/v1/auth/login', json={'username': username, 'password': password})


def test_auth01_sign_in_with_cookie_and_sign_out(client):
    response = login(client, 'ada', 'ada-demo-pass')     # seeded hash uses 600 000 PBKDF2 iterations
    assert response.status_code == 200
    body = response.json()
    assert body['user']['username'] == 'ada' and body['csrfToken'].startswith('csrf_')
    cookie = response.headers['set-cookie']
    assert 'rb_session=' in cookie and 'HttpOnly' in cookie and 'SameSite=lax' in cookie and 'Secure' not in cookie   # plain http locally
    assert client.get('/api/v1/auth/me').json()['user']['id'] == 'U-ADA'
    assert_error(client.post('/api/v1/auth/logout'), 403, 'CSRF_TOKEN_INVALID')
    assert client.post('/api/v1/auth/logout', headers={'X-CSRF-Token': body['csrfToken']}).status_code == 200
    assert_error(client.get('/api/v1/auth/me'), 401, 'UNAUTHENTICATED')


def test_auth01_session_expires_after_8_idle_hours(client):
    login(client, 'ada', 'ada-demo-pass')
    set_clock(client, '2027-01-04T15:59')
    assert client.get('/api/v1/auth/me').status_code == 200      # touch resets the idle timer
    set_clock(client, '2027-01-04T23:58')
    assert client.get('/api/v1/auth/me').status_code == 200
    set_clock(client, '2027-01-05T08:01')
    assert_error(client.get('/api/v1/auth/me'), 401, 'UNAUTHENTICATED')


def test_auth02_everything_but_public_endpoints_needs_sign_in(anon):
    for path in ('/bookings', '/rooms', '/buildings', '/me/notifications', '/reports/utilization?from=2027-01-04&to=2027-01-05', '/audit'):
        assert_error(anon.get(path), 401, 'UNAUTHENTICATED')
    assert anon.get('/health').status_code == 200 and anon.get('/config').status_code == 200
    assert anon.get('/').status_code == 200 and anon.get('/sessions').status_code == 200


def test_nfr05_csrf_token_required_for_cookie_writes(client):
    csrf = login(client, 'ada', 'ada-demo-pass').json()['csrfToken']
    assert_error(client.post('/api/v1/bookings', json=booking()), 403, 'CSRF_TOKEN_INVALID')
    assert_error(client.post('/api/v1/bookings', json=booking(), headers={'X-CSRF-Token': 'csrf_wrong'}), 403, 'CSRF_TOKEN_INVALID')
    assert client.post('/api/v1/bookings', json=booking(), headers={'X-CSRF-Token': csrf}).status_code == 201
    assert client.get('/api/v1/auth/me').json()['csrfToken'] == csrf


@pytest.mark.parametrize('username,password', [('ada', 'wrong-password'), ('nobody', 'whatever-pass')])
def test_auth04_failures_do_not_reveal_whether_user_exists(client, username, password):
    error = assert_error(login(client, username, password), 401, 'INVALID_CREDENTIALS')
    assert error['message'] == 'Username or password is wrong'


def test_auth04_lockout_after_5_failures_for_15_minutes(client):
    for _ in range(5):
        assert_error(login(client, 'ada', 'nope-nope-nope'), 401, 'INVALID_CREDENTIALS')
    error = assert_error(login(client, 'ada', 'ada-demo-pass'), 423, 'ACCOUNT_LOCKED')
    assert error['details'][0]['retryAfterSeconds'] > 0
    set_clock(client, '2027-01-04T08:14')
    assert_error(login(client, 'ada', 'ada-demo-pass'), 423, 'ACCOUNT_LOCKED')
    set_clock(client, '2027-01-04T08:16')
    assert login(client, 'ada', 'ada-demo-pass').status_code == 200


def test_auth04_unknown_usernames_lock_too(client):
    for _ in range(5):
        login(client, 'ghost', 'nope-nope-nope')
    assert_error(login(client, 'ghost', 'nope-nope-nope'), 423, 'ACCOUNT_LOCKED')


def test_auth05_tokens_shown_once_and_revocable(client, ada):
    created = ada.post('/me/tokens', json={'name': 'ci'})
    assert created.status_code == 201
    raw = created.json()['token']
    listed = ada.get('/me/tokens').json()['tokens']
    assert 'token' not in str(listed).lower().replace('tokens', '') or raw not in str(listed)
    token_api = Api(client, raw)
    assert token_api.get('/auth/me').json()['user']['id'] == 'U-ADA'
    assert token_api.post('/bookings', json=booking()).status_code == 201      # tokens need no CSRF header
    ada.delete(f"/me/tokens/{created.json()['id']}")
    assert_error(token_api.get('/auth/me'), 401, 'UNAUTHENTICATED')
    assert_error(ada.post('/me/tokens', json={'name': ' '}), 400, 'VALIDATION_ERROR')


def test_auth03_permission_matrix_on_change_and_cancel(ada, bo, cy, fran, aud):
    created = ada.post('/bookings', json=booking()).json()
    assert_error(bo.post(f"/bookings/{created['id']}/cancel"), 403, 'FORBIDDEN')
    assert_error(bo.patch(f"/bookings/{created['id']}", json={'title': 'Mine now'}), 403, 'FORBIDDEN')
    assert_error(aud.patch(f"/bookings/{created['id']}", json={'title': 'Audit'}), 403, 'FORBIDDEN')
    assert_error(aud.post('/bookings', json=booking(requestKey='aud')), 403, 'FORBIDDEN')
    assert ada.get(f"/bookings/{created['id']}").json()['version'] == 1
    assert cy.patch(f"/bookings/{created['id']}", json={'title': 'By assistant'}).status_code == 200
    assert fran.post(f"/bookings/{created['id']}/cancel").status_code == 200


def test_auth03_admin_only_areas(bo, aud, fran):
    for api in (bo, aud):
        assert_error(api.post('/rooms', json={'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 2}), 403, 'FORBIDDEN')
        assert_error(api.get('/users'), 403, 'FORBIDDEN')
    assert_error(bo.get('/audit'), 403, 'FORBIDDEN')
    assert aud.get('/audit').status_code == 200
    assert aud.get('/reports/utilization', params={'from': '2027-01-04', 'to': '2027-01-08'}).status_code == 200
    assert fran.get('/users').json()['total'] == 5


def test_auth06_admin_creates_and_deactivates_users(client, fran, ada):
    created = fran.post('/users', json={'username': 'dee', 'displayName': 'Dee Novak', 'role': 'employee', 'password': 'dee-demo-pass'})
    assert created.status_code == 201
    dee_id = created.json()['id']
    assert_error(fran.post('/users', json={'username': 'dee', 'displayName': 'Again', 'password': 'dee-demo-pass'}), 409, 'USERNAME_TAKEN')
    assert_error(fran.post('/users', json={'username': 'Bad Name', 'displayName': 'X', 'password': 'dee-demo-pass'}), 400, 'VALIDATION_ERROR')
    assert_error(fran.post('/users', json={'username': 'eve', 'displayName': 'Eve', 'password': 'short'}), 400, 'VALIDATION_ERROR')
    assert login(client, 'dee', 'dee-demo-pass').status_code == 200
    client.cookies.clear()
    future = ada.post('/bookings', json=booking()).json()
    result = fran.patch('/users/U-ADA', json={'active': False}).json()
    assert result['active'] is False and result['cancelledBookings'] == [future['id']]
    assert fran.get(f"/bookings/{future['id']}").json()['cancelReason'] == 'USER_DEACTIVATED'
    notes = client.get('/api/v1/test/outbox', params={'recipient': 'ada', 'type': 'BOOKING_CANCELLED'}).json()['notifications']
    assert len(notes) == 1
    assert_error(login(client, 'ada', 'ada-demo-pass'), 401, 'INVALID_CREDENTIALS')
    assert_error(ada.get('/auth/me'), 401, 'UNAUTHENTICATED')            # existing tokens stop working
    assert fran.patch('/users/U-ADA', json={'active': True}).json()['active'] is True
    assert login(client, 'ada', 'ada-demo-pass').status_code == 200
    assert_error(fran.patch('/users/U-FRAN', json={'active': False}), 409, 'CANNOT_DEACTIVATE_SELF')
    assert_error(fran.patch(f'/users/{dee_id}', json={'role': 'boss'}), 400, 'VALIDATION_ERROR')


def test_auth06_delegation_is_managed_by_admin(fran, bo, cy):
    assert_error(cy.post('/bookings', json=booking(organizerId='U-BO')), 403, 'FORBIDDEN')
    fran.patch('/users/U-BO', json={'delegates': ['U-CY']})
    assert cy.post('/bookings', json=booking(organizerId='U-BO')).status_code == 201
    me = cy.get('/auth/me').json()['user']
    assert [d['id'] for d in me['delegators']] == ['U-ADA', 'U-BO']


def test_password_change(client, ada):
    assert_error(ada.post('/auth/password', json={'currentPassword': 'wrong', 'newPassword': 'brand-new-pass'}), 401, 'INVALID_CREDENTIALS')
    assert ada.post('/auth/password', json={'currentPassword': 'ada-demo-pass', 'newPassword': 'brand-new-pass'}).status_code == 200
    assert login(client, 'ada', 'brand-new-pass').status_code == 200


def test_directory_lists_active_users_only_minimal_fields(ada, fran):
    users = ada.get('/users/directory').json()['users']
    assert {u['username'] for u in users} == {'ada', 'bo', 'cy', 'fran', 'aud'}
    assert {k for u in users for k in u} == {'id', 'username', 'displayName'}          # nothing that tells who the auditors are
    ok = {u['username']: u['canBook'] for u in fran.get('/users/directory').json()['users']}
    assert ok == {'ada': True, 'bo': True, 'cy': True, 'fran': True, 'aud': False}     # BR-14: an auditor cannot be the organizer
