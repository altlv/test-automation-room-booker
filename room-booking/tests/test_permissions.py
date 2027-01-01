"""Who may do what: AUTH-03 (roles), AUTH-08 (single permissions granted by an admin). FEATURE-MAP.md, question 4.

The grid tries every operation of the API as every kind of person. RULES is written from the permission matrix in
REQUIREMENTS.md. An operation that is in none of the three lists below fails the first test, so a new endpoint cannot
be added without saying who may use it."""
import pytest

from booking.model import PERMISSIONS

from .conftest import TUESDAY, WEDNESDAY, assert_error, booking, outbox

SPAN = {'from': '2027-01-04', 'to': '2027-01-08'}
# operation: (permissions that open it; none means facility admins only, whether an auditor may read it, how to call it)
RULES = {
    'GET /users': ((), False, {}), 'POST /users': ((), False, {}), 'PATCH /users/{user_id}': ((), False, {}),
    'PATCH /buildings/{building_id}': (('settings',), False, {}), 'GET /settings': (('settings',), True, {}), 'PATCH /settings': (('settings',), False, {}),
    'POST /buildings/{building_id}/closures': (('closures',), False, {}), 'DELETE /closures/{closure_id}': (('closures',), False, {}),
    'GET /floors?includeRemoved=true': (('floors', 'rooms'), True, {}),
    'POST /buildings/{building_id}/floors': (('floors',), False, {}), 'PATCH /buildings/{building_id}/floors/{floor_id}': (('floors',), False, {}),
    'GET /rooms?includeInactive=true': (('rooms',), True, {}), 'POST /rooms': (('rooms',), False, {}), 'PATCH /rooms/{room_id}': (('rooms',), False, {}),
    'POST /rooms/{room_id}/activate': (('rooms',), False, {}), 'POST /rooms/{room_id}/deactivate': (('rooms',), False, {}),
    'POST /rooms/{room_id}/maintenance': (('rooms',), False, {}), 'DELETE /maintenance/{block_id}': (('rooms',), False, {}),
    'POST /bookings/{booking_id}/approve': (('approvals',), False, {}), 'POST /bookings/{booking_id}/reject': (('approvals',), False, {'reason': 'No'}),
    'GET /waitlist': (('waitlist',), True, {}), 'PATCH /waitlist/{entry_id}': (('waitlist',), False, {}),
    'GET /support/inbox': (('support',), False, {}), 'POST /support/requests/{request_id}/reopen': (('support',), False, {}),
    'GET /reports/utilization': (('reports',), True, SPAN), 'GET /reports/no-shows': (('reports',), True, SPAN), 'GET /reports/right-sizing': (('reports',), True, SPAN),
    'GET /audit': (('audit',), True, {}), 'GET /audit/event-types': (('audit',), True, {}),
}
# Everyone who is signed in; whose bookings, requests or entries they reach is tested object by object (SEC-API1, below).
SIGNED_IN = set('''GET /auth/me|POST /auth/password|GET /me/tokens|POST /me/tokens|DELETE /me/tokens/{token_id}|GET /me/notifications|POST /me/notifications/read-all
POST /me/notifications/{notification_id}/read|GET /me/notification-preferences|PUT /me/notification-preferences|GET /me/calendar-feed|POST /me/calendar-feed
GET /me/waitlist|GET /users/directory|GET /buildings|GET /buildings/{building_id}|GET /buildings/{building_id}/schedule|GET /closures|GET /floors|GET /rooms
GET /rooms/{room_id}|GET /rooms/{room_id}/schedule|GET /rooms/{room_id}/week|GET /rooms/{room_id}/maintenance|GET /find-time|GET /bookings|POST /bookings
GET /bookings/{booking_id}|PATCH /bookings/{booking_id}|POST /bookings/{booking_id}/cancel|POST /bookings/{booking_id}/check-in|POST /bookings/{booking_id}/end
GET /bookings/{booking_id}/other-rooms|GET /bookings/{booking_id}/history|GET /bookings/{booking_id}/calendar.ics|POST /series|GET /series/{series_id}|PATCH /series/{series_id}|POST /series/{series_id}/cancel
POST /waitlist|DELETE /waitlist/{entry_id}|POST /waitlist/{entry_id}/claim|POST /support/requests|GET /me/support-requests|GET /support/requests/{request_id}
POST /support/requests/{request_id}/messages|POST /support/requests/{request_id}/close'''.replace('\n', '|').split('|'))
# No sign-in: start-up, signing in and out, the hackathon's workshop desk (WS-03), and the test hooks (only with ENABLE_TEST_API).
PUBLIC = set('''GET /health|GET /config|GET /metrics|POST /auth/login|POST /auth/logout|GET /sessions|POST /reservations|GET /reservations/{reservation_id}
POST /reservations/{reservation_id}/cancel|POST /test/reset|GET /test/clock|POST /test/clock|POST /test/jobs/{name}/run|GET /test/outbox|DELETE /test/outbox
POST /test/session'''.replace('\n', '|').split('|'))
QUERY = {'GET /find-time': SPAN | {'duration': 30}, 'GET /buildings/{building_id}/schedule': {'date': TUESDAY}, 'GET /rooms/{room_id}/schedule': {'date': TUESDAY},
         'GET /rooms/{room_id}/week': {'date': TUESDAY}}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def grant(fran, *permissions, user='U-BO'):
    return ok(fran.patch(f'/users/{user}', json={'permissions': list(permissions)}))


@pytest.fixture
def pending(ada):
    """Fourteen people need approval (BR-18)."""
    return ok(ada.post('/bookings', json=booking(roomId='R-EMBER', attendeeCount=14, title='All hands', private=True)))


def call(user, operation, extra, pending):
    method, path = operation.split(' ')
    for name, value in {'user_id': 'U-CY', 'building_id': 'B-HQ', 'closure_id': 'CL-none', 'floor_id': '1', 'room_id': 'R-CEDAR', 'block_id': 'MT-none',
                        'booking_id': pending['id'], 'entry_id': 'WL-none', 'request_id': 'SUP-none', 'token_id': 'TK-none', 'notification_id': 'NT-none', 'series_id': 'SR-none'}.items():
        path = path.replace('{' + name + '}', value)
    if method in ('GET', 'DELETE'):
        return getattr(user, method.lower())(path, **({'params': extra} if extra else {}))
    return getattr(user, method.lower())(path, json=extra)


def test_auth08_every_operation_says_who_may_use_it(client):
    documented = {f"{method.upper()} {path.removeprefix('/api/v1')}" for path, methods in client.get('/openapi.json').json()['paths'].items() for method in methods}
    listed = {operation.split('?')[0] for operation in RULES} | SIGNED_IN | PUBLIC
    assert documented == listed
    assert not SIGNED_IN & PUBLIC and not {o for o in RULES if '?' not in o} & (SIGNED_IN | PUBLIC)


@pytest.mark.parametrize('operation', RULES)
def test_auth03_auth08_only_the_right_people_get_through(anon, bo, aud, fran, pending, operation):
    permissions, auditor_reads, extra = RULES[operation]
    before = len(ok(fran.get('/audit', params={'limit': 200}))['entries'])
    assert call(anon, operation, extra, pending).status_code == 401
    assert_error(call(bo, operation, extra, pending), 403, 'FORBIDDEN')
    if auditor_reads:
        ok(call(aud, operation, extra, pending))
    else:
        assert_error(call(aud, operation, extra, pending), 403, 'FORBIDDEN')
    for permission in [p for p in PERMISSIONS if p not in permissions]:          # any other permission does not help
        grant(fran, permission)
        assert_error(call(bo, operation, extra, pending), 403, 'FORBIDDEN')
    grants = len([p for p in PERMISSIONS if p not in permissions])
    assert len(ok(fran.get('/audit', params={'limit': 200}))['entries']) == before + grants          # the refusals changed nothing
    for permission in permissions:                                              # the right one alone is enough to be let in
        grant(fran, permission)
        assert call(bo, operation, extra, pending).status_code not in (401, 403)
    assert call(fran, operation, extra, pending).status_code not in (401, 403)


@pytest.mark.parametrize('operation', sorted(SIGNED_IN))
def test_auth02_everything_else_needs_a_sign_in(anon, pending, operation):
    assert_error(call(anon, operation, QUERY.get(operation, {}), pending), 401, 'UNAUTHENTICATED')


# ---------- what each permission is good for ----------
def test_auth08_floors(bo, fran):
    grant(fran, 'floors')
    assert ok(bo.post('/buildings/B-HQ/floors', json={'id': 9, 'name': 'Loft'}))['name'] == 'Loft'


def test_auth08_rooms_and_maintenance(bo, fran):
    grant(fran, 'rooms')
    ok(bo.post('/rooms', json={'id': 'R-NEW', 'buildingId': 'B-HQ', 'name': 'New', 'floor': 1, 'capacity': 4}))
    ok(bo.post('/rooms/R-NEW/maintenance', json={'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'reason': 'Paint'}))
    assert ok(bo.post('/rooms/R-NEW/deactivate'))['room']['active'] is False
    assert ok(bo.get('/rooms/R-NEW'))['active'] is False          # and can still see it, to put it back


def test_auth08_closures(ada, bo, fran):
    grant(fran, 'closures')
    held = ok(ada.post('/bookings', json=booking()))
    made = ok(bo.post('/buildings/B-HQ/closures', params={'confirm': 'true'}, json={'name': 'Move', 'date': TUESDAY}))
    assert made['cancelledBookings'] == [held['id']]          # it reaches the bookings that are in the way, and only those
    ok(bo.delete(f"/closures/{made['closure']['id']}"))


def test_auth08_waitlist_is_not_a_right_to_book_for_others(ada, bo, cy, fran):
    grant(fran, 'waitlist')
    held = ok(cy.post('/bookings', json=booking()))
    entry = ok(bo.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'userId': 'U-ADA'}))
    ok(cy.post(f"/bookings/{held['id']}/cancel"))
    assert_error(bo.post(f"/waitlist/{entry['id']}/claim", json={'title': 'x', 'attendeeCount': 1, 'requestKey': 'c'}), 403, 'FORBIDDEN')
    assert ok(bo.delete(f"/waitlist/{entry['id']}"))['status'] == 'left'


def test_auth08_bookings(ada, bo, fran):
    held = ok(ada.post('/bookings', json=booking(title='Budget', private=True)))
    assert 'title' not in ok(bo.get(f"/bookings/{held['id']}"))
    assert_error(bo.post(f"/bookings/{held['id']}/cancel"), 403, 'FORBIDDEN')
    grant(fran, 'bookings')
    assert ok(bo.get(f"/bookings/{held['id']}"))['title'] == 'Budget'
    assert ok(bo.patch(f"/bookings/{held['id']}", json={'title': 'Budget 2'}))['title'] == 'Budget 2'
    assert ok(bo.post(f"/bookings/{held['id']}/cancel"))['status'] == 'cancelled'
    assert ok(bo.post('/bookings', json=booking(organizerId='U-ADA', requestKey='K2')))['organizerId'] == 'U-ADA'


def test_auth08_approvals_shows_private_titles_only_while_they_wait(ada, bo, fran, pending):
    other = ok(ada.post('/bookings', json=booking(title='Budget', private=True, requestKey='K2')))
    grant(fran, 'approvals')
    assert ok(bo.get(f"/bookings/{pending['id']}"))['title'] == 'All hands'
    assert 'title' not in ok(bo.get(f"/bookings/{other['id']}"))
    assert ok(bo.post(f"/bookings/{pending['id']}/approve"))['status'] == 'active'
    assert 'title' not in ok(bo.get(f"/bookings/{pending['id']}"))


def test_auth08_support(client, ada, bo, fran):
    asked = ok(ada.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Cold', 'message': 'It is cold.', 'requestKey': 'S1'}))
    assert_error(bo.get(f"/support/requests/{asked['id']}"), 404)
    grant(fran, 'support')
    answered = ok(bo.post(f"/support/requests/{asked['id']}/messages", json={'message': 'Fixed.'}))
    assert answered['status'] == 'answered' and answered['messages'][-1]['fromAdmin'] is True
    assert [n['recipientId'] for n in outbox(client, type='SUPPORT_REPLY')] == ['U-ADA']


def test_auth08_settings(bo, fran):
    grant(fran, 'settings')
    assert ok(bo.patch('/settings', json={'horizonDays': 90}))['rules']['horizonDays'] == 90


def test_auth08_reports_and_audit_log_only_read(bo, fran):
    grant(fran, 'reports', 'audit')
    ok(bo.get('/reports/utilization', params=SPAN))
    assert 'USER_UPDATED' in [e['action'] for e in ok(bo.get('/audit'))['entries']]


# ---------- granting ----------
def test_auth08_nobody_but_an_admin_can_hand_out_rights_not_even_with_every_permission(bo, fran):
    grant(fran, *PERMISSIONS)
    for body in ({'permissions': []}, {'role': 'admin'}, {'password': 'another-pass-1'}):
        assert_error(bo.patch('/users/U-BO', json=body), 403, 'FORBIDDEN')
        assert_error(bo.patch('/users/U-CY', json=body), 403, 'FORBIDDEN')


def test_auth08_a_permission_ends_at_once_and_the_person_is_told(client, bo, fran):
    assert grant(fran, 'rooms', 'floors')['permissions'] == ['floors', 'rooms']
    assert ok(bo.get('/auth/me'))['user']['permissions'] == ['floors', 'rooms']
    ok(bo.get('/rooms', params={'includeInactive': 'true'}))
    grant(fran)
    assert_error(bo.get('/rooms', params={'includeInactive': 'true'}), 403, 'FORBIDDEN')
    told = outbox(client, type='PERMISSIONS_CHANGED')
    assert sorted((n['recipientId'], n['body']) for n in told) == sorted([
        ('U-BO', 'Fran Duval changed what you may manage. You may now: manage floors, manage rooms and maintenance.'),
        ('U-BO', 'Fran Duval changed what you may manage. You may now: nothing beyond your own bookings.')])          # same minute, so no fixed order
    entries = [e for e in ok(fran.get('/audit', params={'entity': 'user'}))['entries'] if e['action'] == 'USER_UPDATED']
    assert sorted((e['before']['permissions'], e['after']['permissions']) for e in entries) == [([], ['floors', 'rooms']), (['floors', 'rooms'], [])]


def test_auth08_saving_the_same_permissions_tells_nobody(client, fran):
    grant(fran, 'rooms')
    grant(fran, 'rooms')
    assert len(outbox(client, type='PERMISSIONS_CHANGED')) == 1


@pytest.mark.parametrize('bad', ['rooms', ['room'], [1], None, ['users'], {'rooms': True}])
def test_auth08_an_unknown_permission_changes_nothing(fran, bad):
    grant(fran, 'audit')
    assert_error(fran.patch('/users/U-BO', json={'permissions': bad}), 400, 'VALIDATION_ERROR')
    assert [u['permissions'] for u in ok(fran.get('/users'))['users'] if u['id'] == 'U-BO'] == [['audit']]


@pytest.mark.parametrize('user', ['U-AUD', 'U-FRAN'])
def test_auth08_admins_and_auditors_are_not_given_single_permissions(fran, user):
    assert_error(fran.patch(f'/users/{user}', json={'permissions': ['rooms']}), 400, 'VALIDATION_ERROR')


@pytest.mark.parametrize('role, meanwhile', [('auditor', ['reports', 'audit']), ('admin', list(PERMISSIONS))])
def test_auth08_a_new_role_replaces_what_was_granted_for_good(fran, role, meanwhile):
    grant(fran, 'rooms')
    assert ok(fran.patch('/users/U-BO', json={'role': role}))['permissions'] == meanwhile
    assert ok(fran.patch('/users/U-BO', json={'role': 'employee'}))['permissions'] == []


def test_auth07_auth08_a_leaver_loses_what_was_granted(fran):
    grant(fran, 'rooms')
    ok(fran.patch('/users/U-BO', json={'active': False}))
    assert ok(fran.patch('/users/U-BO', json={'active': True}))['permissions'] == []


def test_auth08_a_permission_does_not_lift_the_limits_of_a_person(bo, fran):
    """BR-15: only facility admins are exempt from the booking limits."""
    grant(fran, 'bookings')
    ok(bo.post('/bookings', json=booking(start='07:00', end='21:30')))
    assert_error(bo.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K2')), 422, 'DAILY_QUOTA_EXCEEDED')
    ok(bo.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K3', date=WEDNESDAY)))


# ---------- AUTH-10: an open page hears of it ----------
def test_auth10_every_answer_carries_a_mark_that_changes_with_the_rights_and_only_then(client, bo, cy, fran):
    def mark(user=bo, path='/rooms'):
        return user.get(path).headers.get('X-Access')
    first = mark()
    assert first and mark(path='/bookings') == mark(path='/auth/me') == first
    ok(fran.patch('/users/U-BO', json={'displayName': 'Bo M.'}))
    assert mark() == first                                                   # a name is not a right
    marks = [first]
    for body in ({'permissions': ['rooms']}, {'permissions': ['rooms', 'audit']}, {'role': 'admin'}):
        ok(fran.patch('/users/U-BO', json=body))
        marks.append(mark())
    ok(fran.patch('/users/U-BO', json={'role': 'employee'}))
    assert len(set(marks)) == 4 and mark() == first
    before = mark(cy)
    ok(fran.patch('/users/U-BO', json={'delegates': ['U-CY']}))              # Cy may now book for Bo too
    assert mark(cy) != before


def test_auth10_a_refusal_carries_the_mark_too_and_a_stranger_gets_none(anon, bo, fran):
    grant(fran, 'rooms')
    refused = bo.get('/audit')
    assert refused.status_code == 403 and refused.headers['X-Access'] == bo.get('/rooms').headers['X-Access']
    assert 'X-Access' not in anon.get('/config').headers and 'X-Access' not in anon.get('/rooms').headers


def test_auth10_the_mark_does_not_say_what_the_rights_are(bo, fran):
    grant(fran, 'settings')
    mark = bo.get('/rooms').headers['X-Access']
    assert len(mark) == 12 and all(c in '0123456789abcdef' for c in mark)
