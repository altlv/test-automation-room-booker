"""SEC-xx: one test (or more) per OWASP API Security Top 10 (2023) and OWASP Top 10 (2021) item.

The mapping, the controls and the gaps are in REQUIREMENTS.md section 4.1. A test here fails when its control breaks."""
import ast
import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from booking.api import create_app
from .conftest import Api, assert_error, booking

BOOKING_SRC = Path(__file__).resolve().parent.parent / 'booking'


# ---------- API1 / A01: object-level authorization ----------
# SEC-A01 (with SEC-API5 below), NFR-07 (checked on the server) and API-09 (404 for records the caller may not know of).
def test_sec_api1_users_cannot_act_on_other_peoples_objects(ada, bo):
    created = ada.post('/bookings', json=booking()).json()
    assert_error(bo.patch(f"/bookings/{created['id']}", json={'title': 'x'}), 403, 'FORBIDDEN')
    assert_error(bo.post(f"/bookings/{created['id']}/cancel"), 403, 'FORBIDDEN')
    note = ada.get('/me/notifications').json()['notifications'][0]
    assert_error(bo.post(f"/me/notifications/{note['id']}/read"), 404, 'NOTIFICATION_NOT_FOUND')
    token = ada.post('/me/tokens', json={'name': 'mine'}).json()
    assert_error(bo.delete(f"/me/tokens/{token['id']}"), 404, 'TOKEN_NOT_FOUND')
    assert ada.get(f"/bookings/{created['id']}").json()['version'] == 1


def test_sec_api1_private_details_never_reach_other_users(ada, bo):
    ada.post('/bookings', json=booking(private=True, title='Secret salary talk', attendees=['U-CY'], attendeeCount=2))
    for path in ('/bookings', '/rooms/R-BOREAL/schedule?date=2027-01-05', '/buildings/B-HQ/schedule?date=2027-01-05',
                 '/rooms/R-BOREAL/week?date=2027-01-05'):
        text = bo.get(path).text
        assert 'Secret salary talk' not in text and 'Cy Okafor' not in text, path
    assert 'Secret salary talk' in ada.get('/bookings').text


def test_sec_api1_ids_are_random_not_sequential(ada):  # NFR-07: IDs are not guessable sequences
    ids = [ada.post('/bookings', json=booking(requestKey=f'r{i}', start=f'1{i}:00', end=f'1{i}:30')).json()['id'] for i in range(3)]
    assert len({i[3:] for i in ids}) == 3 and all(len(i) == 15 for i in ids)
    assert not all(int(ids[k][3:], 16) + 1 == int(ids[k + 1][3:], 16) for k in range(2))


# ---------- SEC-API2 / SEC-A07: authentication ----------
def test_sec_api2_password_change_ends_other_sessions_and_tokens(client, ada):
    first = client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'})
    other = TestClient(client.app)
    other.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'ada-demo-pass'})
    csrf = first.json()['csrfToken']
    changed = client.post('/api/v1/auth/password', json={'currentPassword': 'ada-demo-pass', 'newPassword': 'a-much-better-pass'},
                          headers={'X-CSRF-Token': csrf})
    assert changed.json() == {'changed': True, 'otherSessionsEnded': True, 'apiTokensRevoked': True}
    assert client.get('/api/v1/auth/me').status_code == 200            # this session stays
    assert_error(other.get('/api/v1/auth/me'), 401, 'UNAUTHENTICATED')
    assert_error(ada.get('/auth/me'), 401, 'UNAUTHENTICATED')            # the old API token is revoked


def test_sec_api2_login_issues_a_new_session_each_time(client):
    a = client.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-demo-pass'}).cookies.get('rb_session')
    b = client.post('/api/v1/auth/login', json={'username': 'bo', 'password': 'bo-demo-pass'}).cookies.get('rb_session')
    assert a and b and a != b


def test_sec_a02_secrets_are_stored_hashed(settings, ada):
    import sqlite3
    raw = ada.post('/me/tokens', json={'name': 'x'}).json()['token']
    db = sqlite3.connect(settings.db_path)
    try:
        assert db.execute('SELECT COUNT(*) FROM api_tokens WHERE hash = ?', (raw,)).fetchone()[0] == 0
        hashes = [r[0] for r in db.execute('SELECT password_hash FROM users')]
        assert all(h.startswith('pbkdf2_sha256$600000$') for h in hashes)
    finally:
        db.close()


# ---------- API3: property-level authorization ----------
def test_sec_api3_no_mass_assignment(ada, fran):
    for field, value in (('status', 'active'), ('id', 'BK-mine'), ('version', 99), ('createdBy', 'U-FRAN')):
        assert_error(ada.post('/bookings', json=booking(**{field: value})), 400, 'UNKNOWN_FIELD')
    created = ada.post('/bookings', json=booking()).json()
    for field in ('status', 'organizerId', 'createdBy', 'version'):
        error = assert_error(ada.patch(f"/bookings/{created['id']}", json={field: 'x'}), 400, 'UNKNOWN_FIELD')   # API-08
        assert error['details'] == [{'field': field}]
    assert ada.get(f"/bookings/{created['id']}").json() == created
    assert_error(fran.patch('/users/U-ADA', json={'passwordHash': 'x'}), 400, 'UNKNOWN_FIELD')


def test_sec_api3_no_sensitive_properties_in_responses(ada, fran):
    texts = [fran.get('/users').text, ada.get('/users/directory').text, ada.get('/auth/me').text, ada.get('/me/tokens').text]
    for text in texts:
        for secret in ('password', 'pbkdf2', 'feed_token', 'feedToken', '"hash"'):
            assert secret not in text


# ---------- API4: resource consumption ----------
def test_sec_api4_body_size_and_chunked_bodies_are_refused(ada):
    big = {'title': 'x' * 70_000}
    assert_error(ada.post('/bookings', json=booking() | big), 413, 'BODY_TOO_LARGE')
    def chunks():
        yield b'{"title": "x"}'
    assert_error(ada.post('/bookings', content=chunks(), headers={'Content-Type': 'application/json'}), 411, 'LENGTH_REQUIRED')
    assert ada.get('/bookings').json()['total'] == 0


def test_sec_api4_list_sizes_and_ranges_are_bounded(ada, fran):
    assert_error(ada.get('/bookings', params={'limit': 1000}), 400, 'VALIDATION_ERROR')
    assert_error(fran.get('/reports/utilization', params={'from': '2027-01-01', 'to': '2029-01-01'}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/find-time', params={'from': '2027-01-04', 'to': '2027-03-04', 'duration': 60}), 400, 'VALIDATION_ERROR')
    assert_error(ada.post('/series', json=booking(recurrence={'frequency': 'daily', 'count': 500})), 400, 'VALIDATION_ERROR')


# ---------- API5 / A01: function-level authorization ----------
def test_sec_api5_admin_functions_refuse_everyone_else(ada, cy, aud):  # SEC-A01, NFR-07
    calls = [('post', '/rooms', {'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 2}), ('patch', '/rooms/R-ATLAS', {'capacity': 1}),
             ('post', '/rooms/R-ATLAS/deactivate', None), ('post', '/buildings/B-HQ/closures', {'name': 'x', 'date': '2027-01-05'}),
             ('post', '/rooms/R-ATLAS/maintenance', {'date': '2027-01-05', 'start': '09:00', 'end': '10:00', 'reason': 'x'}),
             ('post', '/users', {'username': 'zed', 'displayName': 'Z', 'password': 'zed-demo-pass'}), ('patch', '/users/U-BO', {'role': 'admin'}),
             ('patch', '/buildings/B-HQ', {'name': 'x'})]
    for api in (ada, cy, aud):
        for method, path, body in calls:
            response = getattr(api, method)(path, json=body) if body is not None else getattr(api, method)(path)
            assert_error(response, 403, 'FORBIDDEN')
    for api in (ada, cy):
        assert_error(api.get('/audit'), 403, 'FORBIDDEN')
        assert_error(api.get('/reports/no-shows', params={'from': '2027-01-04', 'to': '2027-01-05'}), 403, 'FORBIDDEN')


# ---------- API6: sensitive business flows ----------
def test_sec_api6_booking_flow_cannot_be_hoarded(ada):
    weekdays = ['2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-11', '2027-01-12', '2027-01-13', '2027-01-14',
                '2027-01-15', '2027-01-18', '2027-01-19', '2027-01-20']
    statuses = [ada.post('/bookings', json=booking(requestKey=f'h{i}', date=d)).status_code for i, d in enumerate(weekdays)]
    assert statuses.count(201) == 10 and all(s == 422 for s in statuses[10:])


# ---------- API7 / A10: SSRF ----------
def test_sec_api7_the_server_makes_no_outbound_requests():  # SEC-A10: with no outbound request there is no SSRF
    """No server-side fetch exists to abuse: no HTTP client or socket is imported by the app package."""
    banned = {'urllib.request', 'http.client', 'httpx', 'requests', 'aiohttp', 'socket', 'smtplib', 'ftplib'}
    for path in BOOKING_SRC.glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert not names & banned, f'{path.name} imports {names & banned}'


# ---------- SEC-API8 / SEC-A05: misconfiguration ----------
def test_sec_api8_dns_rebinding_host_is_refused(client, ada):
    response = client.get('/api/v1/health', headers={'Host': 'attacker.example:8765'})
    assert response.status_code == 403 and response.json()['error']['code'] == 'HOST_FORBIDDEN'
    rebound = client.post('/api/v1/bookings', json=booking(), headers={**ada.headers, 'Host': 'attacker.example', 'Origin': 'http://attacker.example'})
    assert rebound.status_code == 403
    assert ada.get('/bookings').json()['total'] == 0


def test_sec_api8_headers_no_cors_no_versions(anon):
    for path in ('/', '/api/v1/health', '/api/v1/nope'):
        response = anon.client.get(path, headers={'Origin': 'http://evil.example'})
        assert 'access-control-allow-origin' not in response.headers
        assert response.headers['x-frame-options'] == 'DENY' and "frame-ancestors 'none'" in response.headers['content-security-policy']
        assert 'server' not in response.headers or 'uvicorn' not in response.headers['server'].lower()


def test_sec_api8_unexpected_errors_reveal_nothing(settings, ada, monkeypatch):
    from booking import bookings
    def boom(*args, **kwargs):
        raise ZeroDivisionError('secret internal detail')
    monkeypatch.setattr(bookings.BookingService, 'list', boom)
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        response = c.get('/api/v1/bookings', headers=ada.headers)
    assert response.status_code == 500 and response.json()['error']['code'] == 'INTERNAL_ERROR'
    assert 'secret' not in response.text and 'Traceback' not in response.text and 'ZeroDivision' not in response.text


def test_sec_api8_test_api_is_off_unless_asked(settings):
    settings.enable_test_api = False
    with TestClient(create_app(settings)) as c:
        for path in ('/api/v1/test/reset', '/api/v1/test/session', '/api/v1/test/clock'):
            assert c.post(path, json={}).status_code == 404


# ---------- API9: inventory ----------
def test_sec_api9_every_route_is_documented_and_versioned(app):
    from fastapi.routing import APIRoute
    schema = app.openapi()
    documented = {path for path in schema['paths']}
    assert all(p.startswith('/api/v1/') for p in documented)
    from booking.api import create_app as factory   # noqa: F401  (the app fixture is the one under test)
    for route in app.router.routes:
        if isinstance(route, APIRoute) and route.include_in_schema:
            assert route.path in documented


# ---------- API10: unsafe consumption ----------
def test_sec_api10_no_third_party_api_is_consumed():
    requirements = (BOOKING_SRC.parent / 'requirements.txt').read_text(encoding='utf-8')
    assert {line.split('==')[0] for line in requirements.splitlines() if '==' in line} == {'fastapi', 'tzdata', 'uvicorn'}


# ---------- A03: injection ----------
def test_sec_a03_sql_injection_probes_are_inert(ada):
    probes = ["' OR '1'='1", "R-ATLAS'; DROP TABLE bookings; --", '" OR 1=1 --']
    for probe in probes:
        assert ada.get('/bookings', params={'organizer': probe}).json()['bookings'] == []
        assert ada.get(f'/rooms/{probe}').status_code == 404
        assert ada.post('/bookings', json=booking(roomId=probe, requestKey=probe)).status_code == 404
    created = ada.post('/bookings', json=booking(title=probes[1])).json()
    assert ada.get(f"/bookings/{created['id']}").json()['title'] == probes[1]
    assert ada.get('/bookings').json()['total'] == 1


def test_sec_a03_markup_is_stored_literally_and_escaped_in_calendar_files(ada):
    title = '<img src=x onerror=alert(1)>;X,Y\nEND:VEVENT\nBEGIN:VEVENT'
    created = ada.post('/bookings', json=booking(title=title)).json()
    assert created['title'] == title
    lines = ada.get(f"/bookings/{created['id']}/calendar.ics").text.split('\r\n')
    assert 'SUMMARY:<img src=x onerror=alert(1)>\\;X\\,Y\\nEND:VEVENT\\nBEGIN:VEVENT' in lines
    assert lines.count('END:VEVENT') == 1 and lines.count('BEGIN:VEVENT') == 1     # no event can be smuggled in


def test_sec_a03_csv_exports_neutralise_formulas(client, fran):
    client.post('/api/v1/auth/login', json={'username': '=HYPERLINK("http://evil.example")', 'password': 'whatever-pass'})
    text = fran.get('/audit', params={'action': 'LOGIN_FAILED', 'format': 'csv'}).text
    row = next(csv.DictReader(io.StringIO(text)))
    assert row['entityId'].startswith("'=")


def test_sec_a03_ui_never_inserts_unescaped_api_text():
    """Static check of the UI: every interpolation inside an HTML template literal goes through esc(), t() or a number."""
    js = (BOOKING_SRC.parent / 'static' / 'js')
    risky = []
    for path in js.glob('*.js'):
        for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if 'innerHTML' in line and '${' in line and 'esc(' not in line and 't(' not in line:
                risky.append(f'{path.name}:{n}')
    assert risky == []


# ---------- A04: insecure design ----------
def test_sec_a04_double_submit_and_lost_update_are_designed_out(ada):
    first = ada.post('/bookings', json=booking()).json()
    assert ada.post('/bookings', json=booking()).json()['id'] == first['id']                     # idempotent create
    ada.patch(f"/bookings/{first['id']}", json={'title': 'A'}, headers={'If-Match': '"1"'})
    assert_error(ada.patch(f"/bookings/{first['id']}", json={'title': 'B'}, headers={'If-Match': '"1"'}), 412, 'PRECONDITION_FAILED')


# ---------- A06 / A08: components and integrity ----------
def test_sec_a06_runtime_dependencies_are_pinned():
    for name in ('requirements.txt', 'requirements-dev.txt'):
        for line in (BOOKING_SRC.parent / name).read_text(encoding='utf-8').splitlines():
            if line and not line.startswith(('#', '-r')):
                assert '==' in line, f'{name}: {line} is not pinned'


def test_sec_a08_audit_log_is_append_only(fran):
    for method in ('post', 'put', 'patch', 'delete'):
        assert getattr(fran, method)('/audit').status_code == 405


# ---------- A09: logging ----------
def test_sec_a09_security_events_are_logged_without_secrets(settings, capsys):
    settings.log_requests = True
    with TestClient(create_app(settings)) as c:
        c.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'wrong-password'})
        token = c.post('/api/v1/test/session', json={'username': 'ada'}).json()
        c.cookies.clear()
        c.get('/api/v1/me/calendar-feed', headers={'Authorization': f"Bearer {token['apiToken']}"})
    out = capsys.readouterr().out
    assert '"status": 401' in out and '"path": "/api/v1/auth/login"' in out
    assert 'wrong-password' not in out and token['apiToken'] not in out and token['csrfToken'] not in out


# ---------- API8 / A04: not-found and rejection answers never repeat caller input (SEC-API8, ERR-04) ----------
MARKER = 'zq7<svg onload=1>'
ESCAPED = MARKER.replace('<', '\\u003c')


def _no_echo(response, status, code):
    error = assert_error(response, status, code)
    text = response.text
    assert 'zq7' not in text, f'{code} repeated the caller input: {text}'
    return error


def test_sec_not_found_answers_are_fixed_text_for_every_id_route(ada, fran):
    from urllib.parse import quote
    bad = quote(MARKER, safe='')
    for client, method, path, code in [
        (ada, 'get', f'/bookings/{bad}', 'BOOKING_NOT_FOUND'),
        (ada, 'post', f'/bookings/{bad}/cancel', 'BOOKING_NOT_FOUND'),
        (ada, 'get', f'/rooms/{bad}', 'ROOM_NOT_FOUND'),
        (ada, 'get', f'/buildings/{bad}', 'BUILDING_NOT_FOUND'),
        (ada, 'get', f'/series/{bad}', 'SERIES_NOT_FOUND'),
        (ada, 'delete', f'/me/tokens/{bad}', 'TOKEN_NOT_FOUND'),
        (ada, 'post', f'/me/notifications/{bad}/read', 'NOTIFICATION_NOT_FOUND'),
        (ada, 'delete', f'/waitlist/{bad}', 'WAITLIST_ENTRY_NOT_FOUND'),
        (fran, 'delete', f'/closures/{bad}', 'CLOSURE_NOT_FOUND'),
        (fran, 'delete', f'/maintenance/{bad}', 'MAINTENANCE_NOT_FOUND'),
        (fran, 'patch', f'/users/{bad}', 'USER_NOT_FOUND'),
    ]:
        kwargs = {'json': {'displayName': 'x'}} if method == 'patch' else {}
        _no_echo(getattr(client, method)(path, **kwargs), 404, code)


def test_sec_unknown_people_in_a_booking_are_reported_without_their_ids(ada):
    _no_echo(ada.post('/bookings', json=booking(organizerId=MARKER)), 422, 'UNKNOWN_USER')
    error = _no_echo(ada.post('/bookings', json=booking(attendees=['U-BO', MARKER], attendeeCount=3)), 422, 'UNKNOWN_USER')
    assert error['details'] == [{'field': 'attendees', 'index': 1}]
    assert ada.get('/bookings').json()['bookings'] == []


def test_sec_unknown_preference_names_and_odd_field_paths_are_not_repeated(ada):
    _no_echo(ada.put('/me/notification-preferences', json={MARKER: True}), 400, 'VALIDATION_ERROR')
    # A framework validation error on a caller-chosen key reports no field rather than the key.
    response = ada.post('/bookings', json=booking(attendeeCount='many'))
    assert_error(response, 400)
    assert all(d['field'] in (None, 'attendeeCount') for d in response.json()['error'].get('details') or [])


def test_sec_workshop_unknown_session_and_reservation_are_fixed_text(client):
    _no_echo(client.post('/reservations', json={'sessionId': MARKER, 'attendeeAlias': 'Ada', 'requestKey': 'K1'}),
             404, 'SESSION_NOT_FOUND')
    _no_echo(client.get('/reservations/zq7-nope'), 404, 'RESERVATION_NOT_FOUND')


def test_sec_no_error_message_in_the_code_formats_caller_input_with_repr():
    """Static guard: a `{x!r}` inside an error message is how the old echoes were written."""
    offenders = []
    for path in BOOKING_SRC.glob('*.py'):
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            # SystemExit messages go to the operator at startup, not to an HTTP client.
            echoes = '!r}' in line or "join(unknown" in line or "join(sorted(unknown" in line
            if ('raise ' in line or 'AppError(' in line) and echoes and 'SystemExit' not in line:
                offenders.append(f'{path.name}:{number}')
    assert offenders == []


def test_sec_field_paths_from_framework_errors_are_reported_only_when_they_look_like_paths():
    """safe_field is a safety net: no route found yet where the framework puts a caller-chosen key in the path,
    so this checks the filter itself (planted defect `return path or None` made only this test fail)."""
    from booking.api import safe_field
    assert safe_field('attendeeCount') == 'attendeeCount'
    assert safe_field('policies.maxDurationMinutes') == 'policies.maxDurationMinutes'
    for hostile in ('<svg onload=1>', 'a\r\nX-Injected: 1', "x' OR '1'='1", 'x' * 65, '', None):
        assert safe_field(hostile) is None, hostile
