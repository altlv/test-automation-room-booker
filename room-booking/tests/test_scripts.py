"""The repository's own tools. Someone who saves or pipes a report must get the report, not a crash."""
from collections import Counter, defaultdict
import os
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'

# Runs the real main() on a small report, so the test needs no coverage data from an earlier run.
RUN_REPORT = """
import sys

import pytest
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import coverage_report as report
report.REPORTS = Path(sys.argv[2])
statement = float(sys.argv[3])
report.build = lambda: ('implemented (\\u2705) pending\\u2192cancelled\\n', {}, statement)
sys.argv = ['coverage_report.py', '--min-statement', '90']
sys.exit(report.main())
"""


def run_report(tmp_path, statement):
    (tmp_path / 'coverage.json').write_text('{}', encoding='utf-8')
    # cp1252 is what Python picks for piped output on Western Windows; set here so the test means the same everywhere.
    return subprocess.run([sys.executable, '-c', RUN_REPORT, str(SCRIPTS), str(tmp_path), str(statement)],
                          capture_output=True, env={**os.environ, 'PYTHONIOENCODING': 'cp1252', 'PYTHONUTF8': '0'}, timeout=60)


def test_the_coverage_report_can_be_piped_on_windows_and_exits_1_only_for_the_gate(tmp_path):
    passed = run_report(tmp_path, 95)
    assert passed.returncode == 0, passed.stderr.decode('utf-8', 'replace')
    assert 'implemented (✅) pending→cancelled' in passed.stdout.decode('utf-8')

    below = run_report(tmp_path, 80)
    assert below.returncode == 1
    assert 'below the gate of 90 %' in below.stdout.decode('utf-8')


def test_every_request_the_security_scan_starts_from_is_accepted():
    """A new operation the scan has no valid request for, or one that signs the scanner out, fails here, not at night."""
    done = subprocess.run([sys.executable, str(SCRIPTS / 'zap_scan.py'), '--dry-run'], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stdout.decode('utf-8', 'replace') + done.stderr.decode('utf-8', 'replace')


def scan_result(statuses, alerts=(), accepted=None, code=0):
    sys.path.insert(0, str(SCRIPTS))
    import zap_scan
    target = zap_scan.Target(app=None, token='', spec={'paths': {'/api/v1/rooms': {'get': {}}}},
                             seen=defaultdict(Counter, {('GET', '/api/v1/rooms'): Counter(statuses)}))
    return zap_scan.judge(target, code, None if alerts is None else list(alerts), accepted or [])


def alert(risk, ref='6-5', path='/api/v1/rooms', param='floor'):
    return {'riskcode': str(risk), 'alert': 'An alert', 'alertRef': ref, 'count': '1',
            'instances': [{'method': 'GET', 'uri': f'http://127.0.0.1:8790{path}?floor=1', 'param': param}]}


REVIEWED = [{'ref': '6-5', 'where': ('GET', '/api/v1/rooms', 'floor'), 'reason': 'harmless there'}, {'ref': '40014-2', 'where': None, 'reason': 'JSON'}]


@pytest.mark.parametrize('why, result', [
    ('an alert nobody accepted', dict(statuses={200: 5}, alerts=[alert(1)])),
    ('the scanner was signed out, so it saw nothing', dict(statuses={401: 5000})),
    ('the scanner was slowed down by the rate limit', dict(statuses={429: 5000})),
    ('the app crashed on some input', dict(statuses={200: 5, 500: 1})),
    ('ZAP stopped early', dict(statuses={200: 5}, code=1)),
    ('ZAP wrote no report', dict(statuses={200: 5}, alerts=None)),
    ('an alert accepted for another parameter', dict(statuses={200: 5}, alerts=[alert(3, param='date')], accepted=REVIEWED)),
    ('an alert accepted for another operation', dict(statuses={200: 5}, alerts=[alert(3, path='/api/v1/users')], accepted=REVIEWED)),
    ('another variant of an accepted rule', dict(statuses={200: 5}, alerts=[alert(3, ref='40014-1')], accepted=REVIEWED)),
])
def test_the_security_scan_fails_when(why, result):
    assert len(scan_result(**result)) == 1, why


def test_the_security_scan_passes_with_only_information_and_accepted_alerts():
    raised = [alert(0, '10104'), alert(3), alert(1, '40014-2', '/api/v1/users', 'name')]
    assert scan_result({200: 5, 400: 900}, raised, REVIEWED) == []


def test_the_load_check_can_still_fill_the_database(settings):
    """NFR-03's script writes rows straight into the tables, so a new column once broke it, and only the nightly run noticed."""
    sys.path.insert(0, str(SCRIPTS))
    import perf
    assert perf.seed(settings.db_path) == 5000
