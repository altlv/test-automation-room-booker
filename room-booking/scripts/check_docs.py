"""Check the docs against the code, so they cannot drift unnoticed. Run from anywhere:

    python room-booking/scripts/check_docs.py

It fails (exit 1) when a doc
  - links to a file that does not exist, or to a heading that is not there;
  - names a pytest function, a browser spec or a feature file that does not exist;
  - cites a requirement ID (VIEW-15, SEC-A06, ...) that REQUIREMENTS.md does not define;
  - leaves a reason a slot cannot be booked out of FEATURE-MAP.md, or a folder or file out of the README's structure;
  - has a feedback row (FEEDBACK.md) without a status, or a product row that is Done without a requirement and a test;
  - has a vetting record (VETTING.md) that leaves out one of the nine lines, or gives no evidence for it;
  - names a planted defect, on a line about planted defects, that e2e/scripts/defects.mjs (or, for the API
    contract, scripts/contract_negative_controls.py) does not have.
It also checks the totals the docs state against what the code holds (planted defects, browser and BDD test counts
are left to the runners: they need Playwright to count).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # room-booking/
REPO = APP.parent
DOCS = [APP / name for name in ('README.md', 'REQUIREMENTS.md', 'TEST-STRATEGY.md', 'EXPLORATORY.md', 'TOUR.md',
                                'TESTING-GUIDE.md', 'EXERCISES.md', 'SOLUTIONS.md', 'ARCHITECTURE.md', 'FEATURE-MAP.md', 'FEEDBACK.md', 'VETTING.md', 'e2e/RESULTS.md',
                                'e2e/RESULTS-ARCHIVE.md')] + \
       [REPO / name for name in ('README.md', 'SECURITY.md', 'tools/README.md', 'docs/README.md')]

REQ_PREFIXES = 'CONF|SUP|VIEW|NOTIF|NFR|API|SEC|CHK|BR|AUTH|SRCH|CAL|ROOM|REC|CLOS|AUD|RPT|WS|AGENT|TEST'
# An ID has a number in it (TEST-10, SEC-A06, API-09); "TEST-STRATEGY" is a file name, not a requirement.
REQ_ID = re.compile(rf'\b((?:{REQ_PREFIXES})-[A-Z]?\d+[a-z]?)\b')
DEFECT_LINE = re.compile(r'planted|defect', re.I)
KEBAB = re.compile(r'`([a-z]+(?:-[a-z0-9]+){2,})`')


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    return re.sub(r'[^a-z0-9 _-]', '', heading.strip().lower()).replace(' ', '-')


def feature_map() -> list[str]:
    """Every reason slot_problem can give is explained in FEATURE-MAP.md, and nothing else is."""
    source = re.search(r'^REASONS = \((.*?)\)', (APP / 'booking/rooms.py').read_text(encoding='utf-8'), re.M | re.S)
    known = set(re.findall(r"'([a-z-]+)'", source[1] if source else ''))
    part = (APP / 'FEATURE-MAP.md').read_text(encoding='utf-8').split('## Can this slot be booked?')[1].split('\n## ')[0]
    listed = set(re.findall(r'^\| `([a-z-]+)` \|', part, re.M))
    return [f'FEATURE-MAP.md: reason {r} is {"not explained" if r in known else "not in booking/rooms.py"}' for r in known ^ listed]


def feedback(defined: set[str], spec_files: set[str]) -> list[str]:
    problems, tests = [], spec_files | {p.name for p in (APP / 'tests').glob('test_*.py')}
    for row in re.findall(r'^\| \d+ \|.*$', (APP / 'FEEDBACK.md').read_text(encoding='utf-8'), re.M):
        cells = [c.strip() for c in row.strip('|').split('|')]
        if not re.match(r'(Done$|Partly: |Open: )', cells[-1]):
            problems.append(f'FEEDBACK.md: row {cells[0]} needs the status Done, "Partly: why" or "Open: why"')
        named = set(re.findall(r'`([\w.-]+\.(?:py|spec\.ts|feature))`', row))
        problems += [f'FEEDBACK.md: row {cells[0]} names {n}, which does not exist' for n in named - tests]
        if len(cells) == 5 and cells[-1] == 'Done' and not (named and set(REQ_ID.findall(cells[2])) & defined):
            problems.append(f'FEEDBACK.md: row {cells[0]} is Done without a requirement and a test')
    return problems


def vetting(text: str) -> list[str]:
    """Every record answers all nine questions, each with something a reader can follow, or says why it was not done."""
    problems = []
    records = re.split(r'^### ', text.split('\n## Records')[1], flags=re.M)[1:]
    for record in records:
        title, rows = record.split('\n', 1)[0].strip(), dict(re.findall(r'^\| ([1-9]) \| ?(.*?) ?\|$', record, re.M))
        for n in '123456789':
            evidence = rows.get(n, '')
            if not re.search(r'`[^`]+`|\]\([^)]+\)|Not done: \S|Not risky: \S', evidence):
                problems.append(f'VETTING.md: record "{title}" has no evidence for question {n}')
    return problems if records else ['VETTING.md: no records']


def structure() -> list[str]:
    """The README's structure tables name every folder and file at the two top levels, and nothing that is gone."""
    text = (REPO / 'README.md').read_text(encoding='utf-8').split('## Repository structure')[1].split('\n## ')[0]
    listed = {p.rstrip('/') for p in re.findall(r'`([^`]+)`', '\n'.join(l.split('|')[1] for l in text.splitlines() if l.startswith('| `')))}
    tracked = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard'], cwd=REPO, capture_output=True, text=True, check=True).stdout.split('\n')
    present = {'/'.join(f.split('/')[:2]) if f.startswith('room-booking/') else f.split('/')[0] for f in tracked if f}
    minor = {f for f in present if f.split('/')[-1].startswith(('.git', '.docker', '.coverage'))} | {'room-booking'}
    return [f'README.md: the structure does not mention {f}' for f in present - listed - minor] + \
           [f'README.md: the structure names {f}, which does not exist' for f in listed if not (REPO / f).exists()]


def facts(defined: set[str]) -> list[str]:
    """Facts the docs repeat in words: the last ID of a range, the schema version, modules and tables, the feature count."""
    problems, read = [], lambda name: (APP / name).read_text(encoding='utf-8')
    last = {p: max(int(i.split('-')[1]) for i in defined if re.fullmatch(p + r'-\d+', i)) for p in ('BR', 'VIEW')}
    for doc in ('README.md', 'TOUR.md', 'TESTING-GUIDE.md', 'ARCHITECTURE.md'):
        for prefix, end in re.findall(r'\b(BR|VIEW)-01(?: to |…)(?:BR|VIEW)-(\d+)', read(doc)):
            if int(end) != last[prefix]:
                problems.append(f'{doc}: says {prefix}-01 to {prefix}-{end}, the last one is {prefix}-{last[prefix]:02}')
    architecture, db = read('ARCHITECTURE.md'), read('booking/db.py')
    version = re.search(r"SCHEMA_VERSION = '(\d+)'", db)[1]
    if f'schema version {version})' not in architecture:
        problems.append(f'ARCHITECTURE.md: does not say schema version {version}')
    modules = [p.name for d, kind in (('booking', '*.py'), ('static/js', '*.js')) for p in (APP / d).glob(kind) if p.stem != '__init__']
    problems += [f'ARCHITECTURE.md: does not mention {m}' for m in modules if m not in architecture]
    drawn = set(re.findall(r'^  class (\w+)', architecture, re.M))
    names = {'maintenance': 'MaintenanceBlock', 'waitlist': 'WaitlistEntry', 'audit': 'AuditEntry'}
    links = {'delegations': 'delegates to', 'booking_attendees': ': attends'}
    for table in re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', db):
        name = names.get(table) or ''.join(w.capitalize() for w in table.split('_'))
        if name not in drawn and name.rstrip('s') not in drawn and f'`{table}`' not in architecture and links.get(table, '\0') not in architecture:
            problems.append(f'ARCHITECTURE.md: table {table} is neither drawn nor listed as not shown')
    features = len(list((APP / 'e2e/features').glob('*.feature')))
    problems += [f'README.md: says {n} features, there are {features}' for n in re.findall(r'(\d+) features,', read('README.md')) if int(n) != features]
    problems += [f'TEST-STRATEGY.md: says {n} docs, this check reads {len(DOCS)}' for n in re.findall(r'\| (\d+) docs \|', read('TEST-STRATEGY.md')) if int(n) != len(DOCS)]
    return problems


def main() -> int:
    py_tests = set(re.findall(r'^def (test_\w+)', '\n'.join(p.read_text(encoding='utf-8') for p in (APP / 'tests').glob('test_*.py')), re.M))
    spec_files = {p.name for p in (APP / 'e2e/tests').glob('*.ts')} | {p.name for p in (APP / 'e2e/features').glob('*.feature')}
    req = (APP / 'REQUIREMENTS.md').read_text(encoding='utf-8')
    defined = set(re.findall(r'^\| ([A-Z]+-[A-Z0-9]+[a-z]?) \|', req, re.M))
    controls = (APP / 'e2e/scripts/defects.mjs').read_text(encoding='utf-8')
    defects = set(re.findall(r"id: '([a-z0-9-]+)'", controls))
    # The pytest-side defects of the API contract (scripts/contract_negative_controls.py) count as known IDs, not in the total.
    contract_defects = set(re.findall(r"id='([a-z0-9-]+)'", (APP / 'scripts/contract_negative_controls.py').read_text(encoding='utf-8')))
    problems: list[str] = []

    for doc in DOCS:
        name = doc.relative_to(REPO).as_posix()
        text = doc.read_text(encoding='utf-8')
        for target in re.findall(r'\]\(([^)#\s]+)(?:#[^)]*)?\)', text):
            if not target.startswith(('http:', 'https:', 'mailto:')) and not (doc.parent / target).exists():
                problems.append(f'{name}: link to missing {target}')
        for target, anchor in re.findall(r'\]\(([^)#\s]*)#([^)\s]+)\)', text):
            if target.startswith(('http:', 'https:')):
                continue
            file = (doc.parent / target) if target else doc
            if file.suffix == '.md' and file.exists():
                heads = {slug(h) for h in re.findall(r'^#{1,6} (.+)$', file.read_text(encoding='utf-8'), re.M)}
                if anchor not in heads:
                    problems.append(f'{name}: no heading #{anchor} in {target or name}')
        for test in set(re.findall(r'`(test_\w+?)(?:_…|…|\*)?`', text)):
            if not test.endswith('_') and not any(t.startswith(test) for t in py_tests):
                problems.append(f'{name}: no pytest named {test}')
        for spec in set(re.findall(r'`(?:e2e/)?(?:tests/|features/)?([\w.-]+\.(?:spec\.ts|feature))`', text)):
            if spec not in spec_files and not spec.startswith('practice.'):       # the reader's own file (EXERCISES.md)
                problems.append(f'{name}: no file {spec}')
        for line in text.splitlines():
            if DEFECT_LINE.search(line):
                for d in KEBAB.findall(line):
                    if d not in defects and d not in contract_defects and not (APP / d).exists():
                        problems.append(f'{name}: no planted defect {d}')
        if doc.name != 'REQUIREMENTS.md':
            for rid in set(REQ_ID.findall(text)):
                if rid not in defined and not re.search(re.escape(rid) + r'\b', req):
                    problems.append(f'{name}: requirement {rid} not in REQUIREMENTS.md')
        for stated in re.findall(r'(\d+) (?:planted )?defects? one at a time|\| (\d+) defects \|', text):
            n = int(next(s for s in stated if s))
            if n != len(defects):
                problems.append(f'{name}: says {n} planted defects, defects.mjs has {len(defects)}')

    problems += vetting((APP / 'VETTING.md').read_text(encoding='utf-8')) + feature_map() + feedback(defined, spec_files) + structure() + facts(defined)

    for p in sorted(set(problems)):
        print(p)
    print(f'checked {len(DOCS)} docs against {len(py_tests)} pytest functions, {len(spec_files)} browser/BDD files, '
          f'{len(defined)} requirement IDs and {len(defects)} planted defects: '
          + (f'{len(set(problems))} problem(s)' if problems else 'no problems'))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
