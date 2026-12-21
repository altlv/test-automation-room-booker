"""Real processes: restart durability (AC-07 style) and the hackathon kit's own verifier."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

APP = Path(__file__).resolve().parent.parent
KIT = APP.parent


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def call(port, method, path, body=None, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', method=method,
                                     data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def start(env):
    process = subprocess.Popen([sys.executable, 'run.py'], cwd=APP, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(150):
        try:
            call(env['PORT'], 'GET', '/health')
            return process
        except OSError:
            if process.poll() is not None:
                raise AssertionError(process.stdout.read().decode())
            time.sleep(0.1)
    process.kill()
    raise AssertionError('server did not start')


def stop(process):
    process.terminate()
    process.wait(timeout=10)


def test_nfr02_state_survives_restart_and_start_never_resets(tmp_path):
    env = os.environ | {'DATA_DIR': str(tmp_path / 'state'), 'PORT': str(free_port()), 'APP_NOW': '2027-01-04T08:00',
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
    """tools/verify.py: real start/stop/restart and 3 race batches of 10 concurrent requests."""
    result = subprocess.run([sys.executable, str(KIT / 'tools' / 'verify.py'), '--source', str(APP), '--adapter', str(APP / 'adapter.json'),
                             '--evidence', str(tmp_path / 'evidence'), '--batches', '3'], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'evidence' / 'report.json').read_text())
    assert report['sourceUnchanged'] and all(r['apiStatus'] == 'PASS' for r in report['results'].values())
