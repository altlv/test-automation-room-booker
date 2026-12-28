"""OWASP ZAP scan of the running app: a dynamic test that attacks the API as a signed-in administrator.

  python scripts/zap_scan.py                needs Docker: start the app, run ZAP against it, judge the result
  python scripts/zap_scan.py --dry-run      no Docker: send each request ZAP would start from once, check it is accepted
  python scripts/zap_scan.py --self-check   needs Docker: scan a target with two planted weaknesses; passes only if ZAP finds both

"No alerts" proves nothing when the scanner only ever saw 401, 404 or 429. So the scan passes only when

  1. ZAP finished, with no alert of Low risk or higher outside ACCEPTED,
  2. every scanned operation (the API contract without NOT_SCANNED) gave ZAP at least one success response, and
  3. the app never answered 500 or above, whatever ZAP sent.

The app under attack is the real one, on a throwaway database with demo data and a frozen clock. Four settings differ:
the rate limit and the two booking quotas are raised, because they would turn most of the attack into refusals (they
have tests of their own), and the job loop is off. The /test endpoints are off, as in normal use, and not scanned.

Writes reports/zap/ at the repository root: zap-report.html, zap-report.json and summary.md.
Requires requirements-dev.txt.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

APP = Path(__file__).resolve().parent.parent
OUT = APP.parent / 'reports' / 'zap'
sys.path.insert(0, str(APP))

from fastapi.testclient import TestClient  # noqa: E402
import uvicorn  # noqa: E402

from booking.api import create_app  # noqa: E402
from booking.config import Clock, Settings, parse_instant  # noqa: E402
from booking.db import Store  # noqa: E402

# ghcr.io/zaproxy/zaproxy:stable on 2026-12-22. Pinned, so a new ZAP release never changes the result by itself.
IMAGE = 'ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c'
PORT = 8790
V1 = '/api/v1'
SPARE_BUILDING, SPARE_ROOM = 'B-WEST', 'R-MILL'
RISKS = {'0': 'Informational', '1': 'Low', '2': 'Medium', '3': 'High'}

# Alerts checked against the code and found harmless. As narrow as possible: the exact variant of the rule (alertRef) and,
# where it is one place, that request and parameter, so the same rule still fails the scan anywhere else. The summary
# names entries ZAP no longer raises. Informational alerts are listed there too and never fail the scan.
ACCEPTED = [
    {'ref': '6-5', 'where': ('POST', f'{V1}/users', 'username'),
     'reason': 'false alarm: ZAP tried the last part of the URL, "users", which is a valid username, so the account was created; usernames never reach a file path'},
    {'ref': '40014-2', 'where': None,
     'reason': 'stored text comes back as JSON with nosniff, never as HTML, and the pages escape it (test_sec_a03_*, security.spec.ts); the HTML variant, 40014-1, is not accepted'},
]

# Operations left out of the scan, with the reason. Everything else in the API contract is scanned.
NOT_SCANNED = {
    'POST /auth/password': "a successful change revokes the caller's API tokens, as it should, and would sign the scanner out of the rest; "
                           'covered by pytest',
}

WEAK_PATH = f'{V1}/self-check/rooms'
SELF_CHECK_EXPECTS = {'SQL injection': ('40018', '40024'), 'missing X-Content-Type-Options': ('10021',)}


@dataclass
class Target:
    app: object
    token: str
    spec: dict
    seen: dict          # (method, route) -> Counter of statuses


def build_target(data_dir, weak=False):
    settings = Settings(data_dir=Path(data_dir), port=PORT, clock=Clock(parse_instant('2027-01-04T08:05')), run_scheduler=False,
                        log_requests=False, rate_limit_per_minute=10**9, quota_active_bookings=10**6, quota_daily_minutes=10**6,
                        allowed_hosts=('127.0.0.1', 'localhost', 'host.docker.internal', 'testserver'))
    Store(settings).reset('demo')
    app = create_app(settings)
    if weak:
        add_weaknesses(app)
    seen = defaultdict(Counter)
    client = TestClient(app, raise_server_exceptions=False)
    token, ids = prepare(client)
    spec = scan_spec(app.openapi(), ids)
    if weak:
        spec['paths'] = {WEAK_PATH: {'get': {'operationId': 'weak', 'responses': {'200': {'description': 'ok'}}, 'parameters': [
            {'name': 'name', 'in': 'query', 'required': True, 'example': 'Cedar', 'schema': {'type': 'string'}}]}}}

    async def recorded(scope, receive, send):
        """Outermost layer: counts what the scanner really got, including errors the app did not handle."""
        if scope['type'] != 'http':
            return await app(scope, receive, send)

        async def note(message):
            if message['type'] == 'http.response.start':
                route = getattr(scope.get('route'), 'path', None)
                if route and scope['path'].startswith(V1) and not route.startswith(V1):
                    route = V1 + route                    # the router leaves its prefix out of the name
                seen[(scope['method'], route or 'no route')][message['status']] += 1
                if weak:
                    message['headers'] = [h for h in message['headers'] if h[0].lower() != b'x-content-type-options']
            await send(message)
        await app(scope, receive, note)

    return Target(recorded, token, spec, seen)


def add_weaknesses(app):
    """--self-check only: a query built from the caller's text. (The other weakness, a missing header, is in recorded().)"""
    @app.get(WEAK_PATH, include_in_schema=False)
    def weak_rooms(name: str):
        connection = sqlite3.connect(':memory:')
        connection.execute("CREATE TABLE rooms AS SELECT 'Cedar' AS name UNION SELECT 'Atlas'")
        return {'rooms': [r[0] for r in connection.execute(f"SELECT name FROM rooms WHERE name = '{name}'")]}


def prepare(client):
    """Sign in and create one record for each operation that needs one, so every scan starts from a request that works."""
    def call(token, method, path, body=None):
        response = client.request(method, V1 + path, json=body, headers={'Authorization': f'Bearer {token}'} if token else {})
        if response.status_code >= 300:
            raise SystemExit(f'Preparing the scan failed: {method} {path} -> {response.status_code} {response.text}')
        data = response.json()
        return data if 'id' in data else next((v for v in data.values() if isinstance(v, dict) and 'id' in v), data)

    def sign_in(name):
        login = client.post(f'{V1}/auth/login', json={'username': name, 'password': f'{name}-demo-pass'}).json()
        made = client.post(f'{V1}/me/tokens', json={'name': 'zap'}, headers={'X-CSRF-Token': login['csrfToken']}).json()
        client.cookies.clear()
        return made['token']

    fran, ada = sign_in('fran'), sign_in('ada')
    slots = iter(f'2027-01-{day:02d}' for day in (5, 6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 25, 26, 27, 28, 29))

    def book(token=fran, room='R-ATLAS', people=2, **changes):
        number = len(made)
        body = {'roomId': room, 'title': 'Scan target', 'attendeeCount': people, 'date': None, 'start': '10:00', 'end': '11:00',
                'requestKey': f'zap-{number}', **changes}
        body['date'] = body['date'] or next(slots)
        made.append(call(token, 'POST', '/bookings', body))
        return made[-1]['id']

    made = []
    ids = {('*', 'booking_id'): book, ('*', 'building_id'): 'B-HQ', ('*', 'room_id'): 'R-CEDAR', ('*', 'user_id'): 'U-BO'}
    # Changes to a building or a room go to ones no other operation uses, or the attack would close the rest down.
    for name in ('PATCH /buildings/{building_id}', 'POST /buildings/{building_id}/closures'):
        ids[name, 'building_id'] = SPARE_BUILDING
    for name in ('PATCH /rooms/{room_id}', 'POST /rooms/{room_id}/deactivate', 'POST /rooms/{room_id}/activate', 'POST /rooms/{room_id}/maintenance'):
        ids[name, 'room_id'] = SPARE_ROOM
    pending = {'room': 'R-EMBER', 'people': 13, 'token': ada}
    ids['POST /bookings/{booking_id}/approve', 'booking_id'] = book(**pending)
    ids['POST /bookings/{booking_id}/reject', 'booking_id'] = book(**pending)
    ids['POST /bookings/{booking_id}/check-in', 'booking_id'] = book(date='2027-01-04', start='08:15', end='08:30')
    ending = book(room='R-CEDAR', date='2027-01-04', start='08:15', end='08:30')
    call(fran, 'POST', f'/bookings/{ending}/check-in')
    ids['POST /bookings/{booking_id}/end', 'booking_id'] = ending
    ids['*', 'floor_id'] = '4'                                   # no rooms on it, so removing it is accepted
    ids['*', 'token_id'] = call(fran, 'POST', '/me/tokens', {'name': 'to revoke'})['id']
    ids['*', 'closure_id'] = call(fran, 'POST', '/buildings/B-HQ/closures', {'name': 'Fire drill', 'date': '2027-02-02', 'start': '09:00', 'end': '10:00'})['id']
    ids['*', 'block_id'] = call(fran, 'POST', '/rooms/R-CEDAR/maintenance', {'date': '2027-02-03', 'start': '12:00', 'end': '14:00', 'reason': 'Repair'})['id']

    hours = iter(range(13, 18))

    def series():
        hour = next(hours)
        return call(fran, 'POST', '/series', {'roomId': 'R-CEDAR', 'title': 'Stand-up', 'attendeeCount': 2, 'date': '2027-02-08',
                                              'start': f'{hour}:00', 'end': f'{hour}:15', 'requestKey': f'zap-series-{hour}', 'recurrence': {'frequency': 'daily', 'count': 2}})['id']
    ids['*', 'series_id'] = series

    def request(closed=False):
        made_request = call(fran, 'POST', '/support/requests', {'topic': 'ROOM', 'roomId': 'R-CEDAR', 'subject': 'Projector', 'message': 'It flickers.',
                                                                'requestKey': f'zap-support-{len(requests)}'})
        requests.append(made_request)
        if closed:
            call(fran, 'POST', f"/support/requests/{made_request['id']}/close", {'resolution': 'Fixed.'})
        return made_request['id']
    requests = []
    ids['*', 'request_id'] = request
    ids['POST /support/requests/{request_id}/reopen', 'request_id'] = lambda: request(closed=True)
    ids['*', 'reservation_id'] = lambda: call(None, 'POST', '/reservations', {'sessionId': 'CT-101', 'attendeeAlias': 'Ada', 'requestKey': f'zap-{time.time_ns()}'})['id']

    def waiting(offered=False):
        day = next(slots)
        taken = book(token=ada, date=day)
        entry = call(fran, 'POST', '/waitlist', {'roomId': 'R-ATLAS', 'date': day, 'start': '10:00', 'end': '11:00'})
        if offered:
            call(ada, 'POST', f'/bookings/{taken}/cancel', {'reason': 'Moved'})
        return entry['id']
    ids['*', 'entry_id'] = waiting
    ids['POST /waitlist/{entry_id}/claim', 'entry_id'] = lambda: waiting(offered=True)
    blocked = next(slots)
    book(token=ada, date=blocked)
    ids['waitlist slot'] = blocked
    ids['*', 'notification_id'] = lambda: call(fran, 'GET', '/me/notifications')['notifications'][0]['id']
    return fran, ids


# Valid values for query parameters, by name; the rest of the optional ones are left as text for ZAP to attack.
QUERY = {'date': '2027-01-05', 'from': '2027-01-04', 'to': '2027-01-08', 'start': '10:00', 'end': '11:00', 'duration': 30, 'floor': 1,
         'minCapacity': 2, 'limit': 20, 'buildingId': 'B-HQ', 'roomId': 'R-CEDAR', 'roomIds': 'R-CEDAR', 'equipment': 'screen', 'q': 'boreal', 'category': 'bookings'}
# Left out of the request ZAP starts from, because no single value is valid on its own.
SKIPPED = {'cursor', 'if-match', 'fromBookingId', '_kind', 'accessibility', 'actor', 'entity', 'entityId', 'action', 'organizer', 'status', 'topic', 'contact',
           'seriesId', 'format', 'confirm', 'cancelOverlapping'}
# Bodies for which the documented example does not work on the prepared data.
BODIES = {
    'POST /reservations': {'sessionId': 'CT-102', 'attendeeAlias': 'Ada', 'requestKey': 'zap-seat'},
    'POST /bookings': {'roomId': 'R-ATLAS', 'title': 'Test strategy sync', 'attendeeCount': 2, 'date': '2027-02-10', 'start': '10:00', 'end': '11:00',
                       'requestKey': 'zap-new', 'private': False, 'attendees': ['U-BO']},
    'PATCH /bookings/{booking_id}': {'title': 'Renamed', 'start': '14:00', 'end': '15:30'},
    'PATCH /users/{user_id}': {'displayName': 'Bo Lind'},
    'POST /buildings/{building_id}/floors': {'id': 6, 'name': 'Library'},
    'PATCH /waitlist/{entry_id}': {'userId': 'U-BO'},
    'PATCH /buildings/{building_id}': {'openingHours': {d: ['06:00', '22:00'] for d in ('mon', 'tue', 'wed', 'thu', 'fri')}},
    'PATCH /rooms/{room_id}': {'capacity': 12, 'policies': {'bufferMinutes': 10}},
    'POST /buildings/{building_id}/closures': {'name': 'Fire drill', 'date': '2027-02-17', 'start': '09:00', 'end': '10:00'},
    'POST /rooms/{room_id}/maintenance': {'date': '2027-02-18', 'start': '12:00', 'end': '14:00', 'reason': 'Projector repair'},
}


def schema_of(value):
    if isinstance(value, bool):
        return {'type': 'boolean', 'example': value}
    if isinstance(value, int):
        return {'type': 'integer', 'example': value}
    if isinstance(value, list):
        return {'type': 'array', 'items': schema_of(value[0]) if value else {'type': 'string'}, 'example': value}
    if isinstance(value, dict):
        return {'type': 'object', 'properties': {k: schema_of(v) for k, v in value.items()}, 'example': value}
    return {'type': 'string', 'example': value}


def scan_spec(published, ids):
    """The API contract as ZAP needs it: every operation except /test, with parameters and a body that work."""
    paths = {}
    for path, operations in published['paths'].items():
        if path.startswith(f'{V1}/test/'):
            continue
        for method, operation in operations.items():
            name = f'{method.upper()} {path.removeprefix(V1)}'
            if name in NOT_SCANNED:
                continue
            parameters = []
            for p in operation.get('parameters', []):
                if p['name'] in SKIPPED:
                    continue
                if p['in'] == 'path':
                    value = ids.get((name, p['name']), ids.get(('*', p['name'])))
                    value = value() if callable(value) else value
                else:
                    value = QUERY.get(p['name'], p['schema'].get('default'))
                if value is None:
                    raise SystemExit(f'{name}: no value for the parameter {p["name"]}; add one to scripts/zap_scan.py')
                parameters.append({'name': p['name'], 'in': p['in'], 'required': True, 'example': value, 'schema': schema_of(value)})
            entry = {'operationId': name, 'parameters': parameters, 'responses': {'200': {'description': 'ok'}}}
            media = operation.get('requestBody', {}).get('content', {}).get('application/json')
            if media is not None:
                body = BODIES.get(name) or (media.get('schema', {}).get('examples') or [{}])[0]
                if name == 'POST /waitlist':
                    body = {'roomId': 'R-ATLAS', 'date': ids['waitlist slot'], 'start': '10:00', 'end': '11:00'}
                entry['requestBody'] = {'required': True, 'content': {'application/json': {'example': body, 'schema': schema_of(body)}}}
            paths.setdefault(path, {})[method] = entry
    return {'openapi': '3.0.3', 'info': {'title': 'Room Booking, scan input', 'version': '1'}, 'paths': paths}


def not_reached(target):
    return [f'{m.upper()} {path} (got {dict(target.seen[(m.upper(), path)]) or "no request"})' for path, operations in target.spec['paths'].items()
            for m in operations if not any(200 <= status < 300 for status in target.seen[(m.upper(), path)])]


def server_errors(target):
    return [f'{method} {route}: {n} x {status}' for (method, route), statuses in sorted(target.seen.items()) for status, n in statuses.items() if status >= 500]


def dry_run(target):
    client = TestClient(target.app, raise_server_exceptions=False)
    refused = []
    for path, operations in target.spec['paths'].items():
        for method, operation in operations.items():
            url, query = path, {}
            for p in operation['parameters']:
                if p['in'] == 'path':
                    url = url.replace('{%s}' % p['name'], str(p['example']))
                else:
                    query[p['name']] = p['example']
            body = operation.get('requestBody', {}).get('content', {}).get('application/json', {}).get('example')
            response = client.request(method, url, params=query, json=body, headers={'Authorization': f'Bearer {target.token}'})
            if response.status_code >= 300:
                refused.append(f'{method.upper()} {path} -> {response.status_code} {response.text[:200]}')
    total = sum(len(o) for o in target.spec['paths'].values())
    print(f'{total - len(refused)} of {total} starting requests accepted')
    for line in refused:
        print('  refused:', line)
    return 1 if refused else 0


PLAN = """
env:
  contexts:
    - name: room-booking
      urls: ["${ZAP_TARGET}"]
      includePaths: ["${ZAP_TARGET}.*"]
  parameters: { failOnError: true, failOnWarning: false, progressToStdout: true }
jobs:
  - type: passiveScan-config
    parameters: { maxAlertsPerRule: 20, scanOnlyInScope: true }
  - type: replacer
    parameters: { deleteAllRules: true }
    rules:
      - { description: Sign in as the administrator, matchType: req_header, matchString: Authorization, matchRegex: false, replacementString: "Bearer TOKEN" }
  - type: openapi
    parameters: { apiFile: /zap/wrk/openapi.json, targetUrl: "${ZAP_TARGET}", context: room-booking }
  - type: spider
    parameters: { context: room-booking, url: "${ZAP_TARGET}/", maxDuration: 2 }
  - type: passiveScan-wait
    parameters: { maxDuration: 5 }
  - type: activeScan
    parameters: { context: room-booking, maxAlertsPerRule: 20 }
    policyDefinition: { defaultStrength: Medium, defaultThreshold: Medium }
  - type: passiveScan-wait
    parameters: { maxDuration: 5 }
  - type: report
    parameters: { template: traditional-json, reportDir: /zap/wrk, reportFile: zap-report.json }
  - type: report
    parameters: { template: traditional-html, reportDir: /zap/wrk, reportFile: zap-report.html, reportTitle: Room Booking, OWASP ZAP scan }
""".replace('reportTitle: Room Booking, OWASP ZAP scan', 'reportTitle: "Room Booking, OWASP ZAP scan"')


def run_zap(target, minutes):
    """Serve the app and run ZAP's plan against it. Returns ZAP's exit code."""
    OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT, 0o777)                                  # the container writes as its own user
    for old in ('zap-report.json', 'zap-report.html', 'summary.md'):
        (OUT / old).unlink(missing_ok=True)
    (OUT / 'openapi.json').write_text(json.dumps(target.spec, indent=1), encoding='utf-8')
    # ZAP does not expand ${...} in header rules: with ${ZAP_TOKEN} here it sent that text and got 401 everywhere.
    plan = OUT / 'plan.yaml'
    plan.write_text(PLAN.replace('Bearer TOKEN', f'Bearer {target.token}'), encoding='utf-8')
    linux = platform.system() == 'Linux'
    url = f'http://{"127.0.0.1" if linux else "host.docker.internal"}:{PORT}'
    server = uvicorn.Server(uvicorn.Config(target.app, host='127.0.0.1', port=PORT, log_level='critical', server_header=False, lifespan='off'))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise SystemExit(f'The app did not start on port {PORT}')
        time.sleep(0.1)
    command = ['docker', 'run', '--rm', '--name', 'room-booking-zap', '-v', f'{OUT}:/zap/wrk:rw', '-e', f'ZAP_TARGET={url}',
               *(['--network', 'host'] if linux else []), IMAGE, 'zap.sh', '-cmd', '-silent', '-autorun', '/zap/wrk/plan.yaml']
    try:
        return subprocess.run(command, timeout=minutes * 60).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(['docker', 'kill', 'room-booking-zap'], capture_output=True)
        print(f'ZAP did not finish within {minutes} minutes')
        return 124
    finally:
        plan.unlink()                                     # holds the token; reports/zap is uploaded
        server.should_exit = True
        thread.join(10)


def read_alerts():
    path = OUT / 'zap-report.json'
    if not path.exists():
        return None
    return [a for site in json.loads(path.read_text(encoding='utf-8'))['site'] for a in site['alerts']]


def acceptance(alert, instance, accepted):
    place = (instance['method'], urlsplit(instance['uri']).path, instance.get('param', ''))
    return next((a for a in accepted if a['ref'] == alert['alertRef'] and a['where'] in (None, place)), None)


def judge(target, code, alerts, accepted):
    """The reasons the scan does not pass; empty when it does."""
    if code != 0 or alerts is None:
        return [f'ZAP did not finish properly (exit code {code}, report {"missing" if alerts is None else "written"})']
    problems = [f"{RISKS[a['riskcode']]}: {a['alert']} ({a['alertRef']}) at {i['method']} {i['uri']} {i.get('param', '')}".rstrip()
                for a in alerts if int(a['riskcode']) >= 1 for i in a['instances'] if acceptance(a, i, accepted) is None]
    problems += [f'never answered with success, so not really scanned: {line}' for line in not_reached(target)]
    problems += [f'the app failed: {line}' for line in server_errors(target)]
    return problems


def summary(target, alerts, problems):
    requests = sum(sum(s.values()) for s in target.seen.values())
    operations = sum(len(o) for o in target.spec['paths'].values())
    lines = ['## OWASP ZAP scan', '', f"**{'FAIL' if problems else 'PASS'}**", '', f'- Requests the app received: {requests}',
             f'- API operations that answered with success at least once: {operations - len(not_reached(target))} of {operations}',
             *(f'- Not scanned: `{name}`: {reason}' for name, reason in NOT_SCANNED.items()),
             f'- Responses of 500 or above: {sum(n for s in target.seen.values() for status, n in s.items() if status >= 500)}', '',
             '| Risk | Alert | Rule | Times | Verdict |', '|---|---|---:|---:|---|']
    for a in sorted(alerts or [], key=lambda a: -int(a['riskcode'])):
        found = [acceptance(a, i, ACCEPTED) for i in a['instances']]
        verdict = 'information only' if a['riskcode'] == '0' else '**to review**' if None in found else f"accepted: {found[0]['reason']}"
        lines.append(f"| {RISKS[a['riskcode']]} | {a['alert']} | {a['alertRef']} | {a['count']} | {verdict} |")
    gone = [a['ref'] for a in ACCEPTED if a['ref'] not in {alert['alertRef'] for alert in alerts or []}]
    lines += ['', f'Accepted but not raised this time, so possibly out of date: {", ".join(gone)}'] if gone else []
    return '\n'.join(lines + [''] + [f'- {p}' for p in problems]) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='no ZAP: check that every starting request is accepted')
    mode.add_argument('--self-check', action='store_true', help='scan a target with planted weaknesses; pass only if ZAP finds them')
    parser.add_argument('--minutes', type=int, default=40, help='stop ZAP after this many minutes and fail')
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data_dir:
        target = build_target(data_dir, weak=args.self_check)
        if args.dry_run:
            return dry_run(target)
        code = run_zap(target, args.minutes)
        alerts = read_alerts()
        if args.self_check:
            raised = {a['pluginid'] for a in alerts or []}
            missed = [name for name, rules in SELF_CHECK_EXPECTS.items() if not raised & set(rules)]
            print('Self-check:', f'ZAP missed: {", ".join(missed)}' if missed else 'ZAP found both planted weaknesses', f'(rules raised: {sorted(raised)})')
            return 1 if missed else 0
        problems = judge(target, code, alerts, ACCEPTED)
        text = summary(target, alerts, problems)
        (OUT / 'summary.md').write_text(text, encoding='utf-8')
        print(text)
        return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
