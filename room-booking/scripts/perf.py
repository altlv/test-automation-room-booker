"""NFR-03 check: 5 000 bookings, 20 rooms, 20 requests/second for 30 s against a real server.

Measures p50/p95 for GET /rooms with a time window, POST /bookings, and GET /bookings with a misspelled search text (SRCH-08,
the slowest kind: nothing matches exactly, so every word is compared). A laptop measurement, not a benchmark:
it states the machine it ran on and should be read as "does the design meet the budget", nothing more.
Usage: python scripts/perf.py [--seconds 30] [--rate 20]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from pathlib import Path
import platform
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

APP = Path(__file__).resolve().parent.parent


def call(port, method, path, body=None, token=None):
    headers = {'Content-Type': 'application/json', 'Authorization': f'Bearer {token}'} if token else {'Content-Type': 'application/json'}
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    return status, (time.perf_counter() - started) * 1000


def seed(db):
    """Add 11 rooms (20 in total) and 5 000 bookings spread over the next 40 weekdays."""
    with sqlite3.connect(db) as c:
        for i in range(11):
            c.execute("INSERT INTO rooms (id, building_id, name, floor, capacity, equipment, accessibility) "
                      "VALUES (?, 'B-HQ', ?, 3, 6, '[\"screen\"]', '[]')", (f'R-PERF{i:02d}', f'Perf {i}'))
        rooms = [r[0] for r in c.execute('SELECT id FROM rooms')]
        day, days = date(2027, 1, 5), []
        while len(days) < 40:
            if day.weekday() < 5 and day.isoformat() != '2027-01-01':
                days.append(day.isoformat())
            day += timedelta(days=1)
        n = 0
        for d in days:
            for room in rooms:
                for start in range(7 * 60, 20 * 60, 60):
                    if n >= 5000:
                        break
                    if (hash((d, room, start)) % 10) < 6:
                        n += 1
                        c.execute("INSERT INTO bookings (id, room_id, organizer_id, created_by, title, private, attendee_count, date, start_min, end_min, "
                                  "request_key, fingerprint, status, created_at, updated_at) VALUES (?,?,?,?,?,0,1,?,?,?,?, 'perf', 'active', 'x', 'x')",
                                  (f'BK-perf{n:05d}', room, 'U-FRAN', 'U-FRAN', f'Perf {n}', d, start, start + 45, f'perf-{n}'))
        return n


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=30)
    parser.add_argument('--rate', type=int, default=20)
    args = parser.parse_args()
    data = Path(tempfile.mkdtemp()) / 'perf'
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    env = os.environ | {'DATA_DIR': str(data), 'PORT': str(port), 'APP_NOW': '2027-01-04T08:00', 'ENABLE_TEST_API': '1',
                        'RUN_SCHEDULER': '0', 'LOG_REQUESTS': '0'}
    subprocess.run([sys.executable, 'run.py', '--reset'], cwd=APP, env=env, check=True, capture_output=True)
    bookings = seed(data / 'booking.db')
    server = subprocess.Popen([sys.executable, 'run.py'], cwd=APP, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                call(port, 'GET', '/health'); break
            except OSError:
                time.sleep(0.1)
        token = json.loads(urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/api/v1/test/session', method='POST',
                           data=b'{"username": "fran"}', headers={'Content-Type': 'application/json'})).read())['apiToken']
        results = {'search': [], 'create': [], 'find': []}
        statuses = {'search': {}, 'create': {}, 'find': {}}

        def one(i):
            if i % 10 == 9:
                kind, (status, ms) = 'find', call(port, 'GET', '/api/v1/bookings?q=boreel%20duvall&limit=50', token=token)
            elif i % 2:
                kind, (status, ms) = 'search', call(port, 'GET', f'/api/v1/rooms?date=2027-01-{5 + i % 20:02d}&start=10:00&end=11:00', token=token)
            else:
                d = date(2027, 1, 5) + timedelta(days=i % 50)
                kind, (status, ms) = 'create', call(port, 'POST', '/api/v1/bookings', {'roomId': f'R-PERF{i % 11:02d}', 'title': 'Load', 'attendeeCount': 1,
                                                    'date': d.isoformat(), 'start': f'{7 + i % 12:02d}:15', 'end': f'{7 + i % 12:02d}:30', 'requestKey': f'load-{i}'}, token)
            results[kind].append(ms)
            statuses[kind][status] = statuses[kind].get(status, 0) + 1

        total = args.seconds * args.rate
        with ThreadPoolExecutor(max_workers=16) as pool:
            started = time.perf_counter()
            for i in range(total):
                pool.submit(one, i)
                time.sleep(max(0, started + (i + 1) / args.rate - time.perf_counter()))
        report = {'machine': f'{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}, Python {platform.python_version()}',
                  'bookings': bookings, 'rooms': 20, 'rate': args.rate, 'seconds': args.seconds}
        for kind, values in results.items():
            values.sort()
            report[kind] = {'requests': len(values), 'statuses': statuses[kind], 'p50_ms': round(statistics.median(values), 1),
                            'p95_ms': round(values[int(len(values) * 0.95) - 1], 1), 'max_ms': round(values[-1], 1)}
        report['meetsBudget'] = all(report[k]['p95_ms'] < 200 for k in results)
        print(json.dumps(report, indent=2))
        return 0 if report['meetsBudget'] else 1
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == '__main__':
    sys.exit(main())
