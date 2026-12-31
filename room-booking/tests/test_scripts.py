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


@pytest.mark.parametrize('row, missing', [('| 3 | yes, all of them |', ['3']), ('', ['3']), ('| 3 | Not done: no time |', []), ('| 3 | `test_x` failed |', [])])
def test_a_vetting_record_needs_evidence_for_every_question(row, missing):
    """A tick is not evidence: a record names something a reader can follow, or says why it was not done."""
    sys.path.insert(0, str(SCRIPTS))
    import check_docs
    rows = [row if n == 3 else f'| {n} | `proof` |' for n in range(1, 10)]
    said = check_docs.vetting('intro\n## Records\n\n### 2027-01-04: a change\n\n' + '\n'.join(rows) + '\n')
    assert [p[-1] for p in said] == missing


def record(title, reviewers):
    return f'### {title}\n\n| # | Evidence |\n| --- | --- |\n| 8 | Not done: a person |\n| 9 | {reviewers} |\n\n'


@pytest.mark.parametrize('changed, new, passes', [
    ('booking/users.py', '', False),                                                       # risky, and nothing written down
    ('booking/users.py', record('B', 'Not done: no time'), False),                         # written down that nobody looked
    ('booking/users.py', record('B', 'Not risky: only a rename'), False),                  # the author does not get to say so
    ('booking/users.py', record('B', '4 findings, all fixed: [table](#b)'), True),
    ('booking/users.py', record('C', 'Not done: small') + record('B', '1 finding, see `test_x`'), False),   # B says nothing about C
    ('booking/users.py', record('C', '1 finding, see `test_x`') + record('B', 'Not done: small'), True),
    ('booking/reports.py', '', True),                                                      # not one of the risky files
    ('static/styles.css', '', True),
])
def test_a_risky_change_needs_a_new_record_of_the_three_reviews(changed, new, passes):
    sys.path.insert(0, str(SCRIPTS))
    import vetting
    old = record('A', '3 findings: [table](#a)')
    problem = vetting.missing_review([f'room-booking/{changed}', 'README.md'], f'x\n## Records\n\n{old}', f'x\n## Records\n\n{new}{old}')
    assert (problem is None) == passes, problem


def test_a_review_added_to_an_earlier_record_counts_too():
    sys.path.insert(0, str(SCRIPTS))
    import vetting
    before, now = (f'x\n## Records\n\n{record("A", says)}' for says in ('Not done: later', '2 findings: [table](#a)'))
    assert vetting.missing_review(['room-booking/booking/users.py'], before, now) is None


def test_every_file_called_risky_exists():
    sys.path.insert(0, str(SCRIPTS))
    import vetting
    assert [f for f in vetting.RISKY if not (vetting.REPO / f).is_file()] == []


def test_each_reviewer_gets_only_what_the_brief_says(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    import vetting
    vetting.prepare('who may book', tmp_path / 'review', 8791)
    seen = {who: sorted(p.name for p in (tmp_path / 'review' / who).iterdir()) for who in vetting.SEES}
    common = ['BRIEF.md', 'REQUIREMENTS.md', 'notes']
    assert seen == {'requirements': common, 'attacker': sorted([*common, 'booking', 'static']), 'sceptic': sorted([*common, 'e2e', 'tests'])}
    assert sorted(p.name for p in (tmp_path / 'review' / 'sceptic' / 'e2e').iterdir()) == ['features', 'steps', 'support', 'tests']
    for who in vetting.SEES:
        text = (tmp_path / 'review' / who / 'REQUIREMENTS.md').read_text(encoding='utf-8')
        assert 'BR-14' in text and '## 9. Open questions' not in text                       # not what the author already knows
        assert 'who may book' in (tmp_path / 'review' / who / 'BRIEF.md').read_text(encoding='utf-8')
