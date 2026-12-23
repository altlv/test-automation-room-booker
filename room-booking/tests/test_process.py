"""Real processes: restart durability (AC-07 style) and the hackathon kit's own verifier."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

APP = Path(__file__).resolve().parent.parent
KIT = APP.parent


def call(port, method, path, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', method=method,
                                     data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def start(env):
    """Starts the app on a port the system picks and puts it in env['PORT']. Picking one here first would leave a gap in
    which another test's server could take it and answer in this one's place."""
    process = subprocess.Popen([sys.executable, 'run.py'], cwd=APP, env=env | {'PORT': '0'}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = ''
    for line in iter(process.stdout.readline, b''):
        output += line.decode()
        if found := re.search(r'Room Booking on http://127\.0\.0\.1:(\d+) ', output):
            env['PORT'] = found[1]
            return process
    raise AssertionError(f'server did not start: {output}')


def stop(process):
    process.terminate()
    process.wait(timeout=10)


def test_nfr02_state_survives_restart_and_start_never_resets(tmp_path):
    env = os.environ | {'DATA_DIR': str(tmp_path / 'state'), 'APP_NOW': '2027-01-04T08:00',
                        'ENABLE_TEST_API': '1', 'RUN_SCHEDULER': '0', 'LOG_REQUESTS': '0'}
    subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=env, check=True, capture_output=True)
    process = start(env)
    try:
        token = call(env['PORT'], 'POST', '/api/v1/test/session', {'username': 'ada'})['apiToken']
        body = {'roomId': 'R-ATLAS', 'title': 'Keep', 'attendeeCount': 2, 'date': '2027-01-05', 'start': '09:00', 'end': '10:00', 'requestKey': 'P1'}
        kept = call(env['PORT'], 'POST', '/api/v1/bookings', body, token)
        gone = call(env['PORT'], 'POST', '/api/v1/bookings', body | {'title': 'Drop', 'start': '10:00', 'end': '11:00', 'requestKey': 'P2'}, token)
        gone = call(env['PORT'], 'POST', f"/api/v1/bookings/{gone['id']}/cancel", {}, token)
        seat = call(env['PORT'], 'POST', '/reservations', {'sessionId': 'CT-102', 'attendeeAlias': 'Ada', 'requestKey': 'S1'})
    finally:
        stop(process)
    process = start(env)
    try:
        assert call(env['PORT'], 'GET', f"/api/v1/bookings/{kept['id']}", token=token) == kept
        assert call(env['PORT'], 'GET', f"/api/v1/bookings/{gone['id']}", token=token) == gone
        assert call(env['PORT'], 'GET', f"/reservations/{seat['id']}") == seat
        assert call(env['PORT'], 'GET', '/sessions')['sessions'][1]['activeCount'] == 1
    finally:
        stop(process)


def test_nfr02_a_second_start_on_a_taken_port_fails_without_announcing_an_address(tmp_path):
    """Otherwise it points people at someone else's server: here, one with other data."""
    env = os.environ | {'DATA_DIR': str(tmp_path / 'one'), 'APP_NOW': '2027-01-04T08:00', 'RUN_SCHEDULER': '0'}
    second = env | {'DATA_DIR': str(tmp_path / 'two')}
    for e in (env, second):
        subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=e, check=True, capture_output=True)
    process = start(env)
    try:
        call(env['PORT'], 'GET', '/health')
        refused = subprocess.run([sys.executable, 'run.py'], cwd=APP, env=second | {'PORT': env['PORT']}, capture_output=True, timeout=30)
    finally:
        stop(process)
    assert refused.returncode != 0
    assert b'Room Booking on' not in refused.stdout


def test_test07_launcher_refuses_test_api_off_loopback(tmp_path):
    env = os.environ | {'DATA_DIR': str(tmp_path / 'state'), 'ENABLE_TEST_API': '1', 'HOST': '0.0.0.0'}
    subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=env, check=True, capture_output=True)
    result = subprocess.run([sys.executable, 'run.py'], cwd=APP, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and 'ENABLE_TEST_API=1 is refused' in result.stderr


def test_old_schema_is_refused(tmp_path):
    import sqlite3
    env = os.environ | {'DATA_DIR': str(tmp_path / 'state')}
    subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=env, check=True, capture_output=True)
    with sqlite3.connect(tmp_path / 'state' / 'booking.db') as connection:
        connection.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    result = subprocess.run([sys.executable, 'run.py'], cwd=APP, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and 'older schema' in result.stderr


def test_reset_refuses_a_foreign_database(tmp_path):
    data = tmp_path / 'foreign'
    data.mkdir()
    (data / 'booking.db').write_bytes(b'not ours')
    result = subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=os.environ | {'DATA_DIR': str(data)}, capture_output=True, text=True)
    assert result.returncode == 1 and 'unmarked database' in result.stderr
    assert (data / 'booking.db').read_bytes() == b'not ours'


def test_start_without_reset_fails_clearly(tmp_path):
    result = subprocess.run([sys.executable, 'run.py'], cwd=APP, env=os.environ | {'DATA_DIR': str(tmp_path / 'empty')}, capture_output=True, text=True)
    assert result.returncode == 2 and 'Run with --reset first' in result.stderr


def test_hackathon_verifier_passes(tmp_path):
    """WS-02. tools/verify.py: real start/stop/restart and 10 race batches of 10 concurrent requests."""
    result = subprocess.run([sys.executable, str(KIT / 'tools' / 'verify.py'), '--source', str(APP), '--adapter', str(APP / 'adapter.json'),
                             '--evidence', str(tmp_path / 'evidence'), '--batches', '10'], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'evidence' / 'report.json').read_text())
    assert report['sourceUnchanged'] and all(r['apiStatus'] == 'PASS' for r in report['results'].values())


def test_test08_two_servers_side_by_side_share_no_data(tmp_path):
    servers = []
    try:
        for name in ('one', 'two'):
            env = os.environ | {'DATA_DIR': str(tmp_path / name), 'APP_NOW': '2027-01-04T08:00',
                                'ENABLE_TEST_API': '1', 'RUN_SCHEDULER': '0', 'LOG_REQUESTS': '0'}
            subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=env, check=True, capture_output=True)
            process = start(env)
            servers.append((env['PORT'], process))
        tokens = [call(port, 'POST', '/api/v1/test/session', {'username': 'ada'})['apiToken'] for port, _ in servers]
        body = {'roomId': 'R-ATLAS', 'title': 'Only here', 'attendeeCount': 2, 'date': '2027-01-05', 'start': '09:00', 'end': '10:00', 'requestKey': 'P1'}
        call(servers[0][0], 'POST', '/api/v1/bookings', body, tokens[0])
        totals = [call(port, 'GET', '/api/v1/bookings', token=token)['total'] for (port, _), token in zip(servers, tokens)]
        assert totals == [1, 0]
    finally:
        for _, process in servers:
            stop(process)
