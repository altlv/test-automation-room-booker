"""Check the docs against the code, so they cannot drift unnoticed. Run from anywhere:

    python room-booking/scripts/check_docs.py

It fails (exit 1) when a doc
  - links to a file that does not exist, or to a heading that is not there;
  - names a pytest function, a browser spec or a feature file that does not exist;
  - cites a requirement ID (VIEW-15, SEC-A06, ...) that REQUIREMENTS.md does not define;
  - names a planted defect, on a line about planted defects, that e2e/scripts/defects.mjs (or, for the API
    contract, scripts/contract_negative_controls.py) does not have.
It also checks the totals the docs state against what the code holds (planted defects, browser and BDD test counts
are left to the runners: they need Playwright to count).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # room-booking/
REPO = APP.parent
DOCS = [APP / name for name in ('README.md', 'REQUIREMENTS.md', 'TEST-STRATEGY.md', 'EXPLORATORY.md', 'TOUR.md',
                                'TESTING-GUIDE.md', 'EXERCISES.md', 'SOLUTIONS.md', 'ARCHITECTURE.md', 'e2e/RESULTS.md')] + \
       [REPO / name for name in ('README.md', 'SECURITY.md', 'tools/README.md', 'docs/README.md')]

REQ_PREFIXES = 'SUP|VIEW|NOTIF|NFR|API|SEC|CHK|BR|AUTH|SRCH|CAL|ROOM|REC|CLOS|AUD|RPT|WS|AGENT|TEST'
# An ID has a number in it (TEST-10, SEC-A06, API-09); "TEST-STRATEGY" is a file name, not a requirement.
REQ_ID = re.compile(rf'\b((?:{REQ_PREFIXES})-[A-Z]?\d+[a-z]?)\b')
DEFECT_LINE = re.compile(r'planted|defect', re.I)
KEBAB = re.compile(r'`([a-z]+(?:-[a-z0-9]+){2,})`')


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    return re.sub(r'[^a-z0-9 _-]', '', heading.strip().lower()).replace(' ', '-')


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

    for p in sorted(set(problems)):
        print(p)
    print(f'checked {len(DOCS)} docs against {len(py_tests)} pytest functions, {len(spec_files)} browser/BDD files, '
          f'{len(defined)} requirement IDs and {len(defects)} planted defects: '
          + (f'{len(set(problems))} problem(s)' if problems else 'no problems'))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
