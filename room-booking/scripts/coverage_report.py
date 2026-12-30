"""Coverage report: several named, measurable coverage measures, each stated with what it counts and over what.

"Coverage" on its own means nothing: complete coverage is always complete only against one chosen population of
things to cover (Kaner, "Software Negligence and Testing Coverage", lists 101 such measures and calls the list
incomplete). This report computes the ones this repository can measure automatically on every run, names each one
precisely, and lists what each leaves uncovered. Following Marick ("How to Misuse Code Coverage"), the numbers are for
finding weakly tested areas to think about, not targets: only statement coverage has a gate, kept from before.

  Cem Kaner, "Software Negligence and Testing Coverage": https://kaner.com/pdfs/negligence_and_testing_coverage.pdf
  Brian Marick, "How to Misuse Code Coverage": http://www.exampler.com/testing-com/writings/coverage.pdf

Measures, all from one pytest run (run pytest with --cov=booking --cov-report=json:../reports/coverage.json first):

  1. Statement coverage  - executable Python statements in booking/ that ran at least once.
  2. Branch coverage     - branch outcomes (each way out of an if, while, for, try...) in booking/ taken at least once.
  3. Function coverage   - functions and methods in booking/ entered at least once.
  4. State coverage      - statuses each record type (booking, waitlist entry, support request, workshop reservation)
                           reached at least once, against the state models below.
  5. Transition coverage - status changes (0-switch: single from -> to steps) made at least once, against the models.
  6. API operation coverage - documented operations (docs/openapi.json) that returned a success status.
  7. API response coverage  - documented (operation, status code) pairs that some test received.
  8. Requirement citation coverage - implemented requirements (REQUIREMENTS.md, status ✅) whose ID appears in at least
                           one automated test or check, as text (BR-10) or in a pytest name (test_room08_...,
                           test_clos01_02_04_...). Requirements that no automated test cites and whose status says
                           "checked by hand" are counted on their own as manual: they stay in the total, but are not
                           listed as gaps. A citation is a trace, not proof that the test checks the requirement.

Not measured here: planted-defect detection (an audit run on demand, negative-controls.yml), browser JavaScript
coverage, data, timing, platform and usability coverage, and faults of omission, which no code coverage can find.

Usage, after pytest:   python scripts/coverage_report.py [--min-statement 90]
Writes reports/coverage-report.md and reports/coverage-report.json at the repository root, prints the Markdown, and
exits 1 only when statement coverage is below --min-statement.
"""
import argparse
import json
from pathlib import Path
import re
import sys

APP = Path(__file__).resolve().parent.parent
REPORTS = APP.parent / 'reports'
sys.path.insert(0, str(APP))

from booking.bookings import TRANSITIONS  # noqa: E402  BR-23, the booking state model in the code

PREFIXES = 'CONF|SUP|VIEW|NOTIF|NFR|API|SEC|CHK|BR|AUTH|SRCH|CAL|ROOM|REC|CLOS|AUD|RPT|WS|AGENT|TEST'
REQ_ID = re.compile(rf'\b((?:{PREFIXES})-(?:API|[A-Z])?\d+[a-z]?)\b')
# Pytest names carry IDs in lower case: test_room08_..., test_sec_api1_..., test_srch01_srch06_...; the numbers right
# after an ID share its prefix: test_clos01_02_04_... is CLOS-01, CLOS-02 and CLOS-04.
TEST_NAME = re.compile(r'^\s*(?:async )?def test_(\w+)', re.M)
NAME_ID = re.compile(rf'(?:^|_)({PREFIXES.lower()})_?((?:api|a)?\d+[a-z]?(?:_\d\d(?=_|$))*)(?=_|$)')
# The checks in scripts/ that test the app itself and run in CI. Not check_docs.py or this file (they name IDs only as
# examples), nor contract_negative_controls.py (it tests the tests).
CHECK_SCRIPTS = ('perf.py', 'export_openapi.py', 'contract_coverage.py', 'container_check.py')

# State models: initial statuses and allowed single-step changes, with where each comes from.
BOOKING_EDIT = {('active', 'pending'), ('pending', 'active')}   # PATCH /bookings: a new time may need (or lose) approval
MODELS = {
    'booking': {
        'source': 'BR-23 (TRANSITIONS in booking/bookings.py) plus the change rule in BookingService.change (open question 3)',
        'initial': {'pending', 'active'},
        'transitions': {(a, b) for a, targets in TRANSITIONS.items() for b in targets} | BOOKING_EDIT,
    },
    'waitlist': {
        'source': 'booking/waitlist.py (offer, expire, leave, claim, withdraw)',
        'initial': {'waiting'},
        'transitions': {('waiting', 'offered'), ('offered', 'claimed'), ('offered', 'expired'), ('waiting', 'left'),
                        ('offered', 'left'), ('offered', 'waiting')},
    },
    'support': {
        'source': 'booking/support.py (reply, close, reopen; SUP-03)',
        'initial': {'open'},
        'transitions': {('open', 'answered'), ('answered', 'open'), ('open', 'closed'), ('answered', 'closed'),
                        ('closed', 'open')},
    },
    'workshop': {
        'source': 'booking/workshops.py (hackathon reservations: reserve, cancel)',
        'initial': {'active'},
        'transitions': {('active', 'cancelled')},
    },
}


def pct(part, whole):
    return 100.0 * part / whole if whole else 100.0


def code_measures():
    data = json.loads((REPORTS / 'coverage.json').read_text(encoding='utf-8'))
    t = data['totals']
    functions, missed_functions = 0, []
    for file, info in sorted(data['files'].items()):
        for name, fn in info.get('functions', {}).items():
            if not name:                      # module level code, not a function
                continue
            functions += 1
            if fn['summary']['covered_lines'] == 0 and fn['summary']['num_statements'] > 0:
                missed_functions.append(f"{Path(file).as_posix()}::{name}")
    return {
        'statement': (t['covered_lines'], t['num_statements']),
        'branch': (t['covered_branches'], t['num_branches']),
        'function': (functions - len(missed_functions), functions),
        'missed_functions': missed_functions,
        'branch_enabled': t['num_branches'] > 0,
    }


def state_measures():
    seen = set()
    for f in sorted((REPORTS / 'coverage').glob('state-seen-*.json')):
        seen |= {tuple(x) for x in json.loads(f.read_text(encoding='utf-8'))}
    result = {}
    for entity, model in MODELS.items():
        states = model['initial'] | {s for pair in model['transitions'] for s in pair}
        made = {(a, b) for e, a, b in seen if e == entity and a != '(new)'}
        reached = {b for e, a, b in seen if e == entity}
        result[entity] = {
            'source': model['source'],
            'states': (len(states & reached), len(states)),
            'transitions': (len(model['transitions'] & made), len(model['transitions'])),
            'missed_states': sorted(states - reached),
            'missed_transitions': sorted(model['transitions'] - made),
            'unmodelled': sorted(made - model['transitions']),
        }
    return result


def api_measures():
    spec = json.loads((APP / 'docs' / 'openapi.json').read_text(encoding='utf-8'))
    seen = {tuple(x) for f in sorted((REPORTS / 'contract').glob('contract-seen-*.json'))
            for x in json.loads(f.read_text(encoding='utf-8'))}
    ops = ops_ok = pairs = pairs_seen = 0
    missed_pairs = []
    for path, operations in spec['paths'].items():
        for method, operation in operations.items():
            got = {s for m, p, s in seen if m == method.upper() and p == path}
            ops += 1
            ops_ok += any(200 <= s < 300 for s in got)
            for code in operation['responses']:
                if code == 'default':
                    continue
                pairs += 1
                if int(code) in got:
                    pairs_seen += 1
                else:
                    missed_pairs.append(f'{method.upper()} {path} {code}')
    return {'operations': (ops_ok, ops), 'responses': (pairs_seen, pairs), 'missed_responses': missed_pairs}


def ids_in(text, defined):
    """Requirement IDs cited in a test file: as text (BR-10) or in a pytest name (test_br10_...)."""
    found = set(REQ_ID.findall(text)) & defined
    for name in TEST_NAME.findall(text):
        for prefix, numbers in NAME_ID.findall(name):
            for number in numbers.split('_'):
                found |= {f'{prefix}-{number}'.upper(), f'{prefix}-{number.zfill(2)}'.upper()} & defined
    return found


def requirement_measures():
    rows = re.findall(r'^\| ([A-Z]+-[A-Z0-9]+[a-z]?) \|.*\| ([^|]*)\|\s*$', (APP / 'REQUIREMENTS.md').read_text(encoding='utf-8'), re.M)
    implemented = {rid for rid, status in rows if '✅' in status}
    by_hand = {rid for rid, status in rows if '✅' in status and 'checked by hand' in status}
    defined = {rid for rid, _ in rows}
    layers = {
        'pytest': sorted((APP / 'tests').glob('test_*.py')),
        'browser': sorted((APP / 'e2e' / 'tests').glob('*.spec.ts')),
        'BDD': sorted((APP / 'e2e' / 'features').glob('*.feature')) + sorted((APP / 'e2e' / 'steps').glob('*.ts')),
        'scripts': [APP / 'scripts' / name for name in CHECK_SCRIPTS],
    }
    cited = {name: {r for f in files for r in ids_in(f.read_text(encoding='utf-8'), defined)} for name, files in layers.items()}
    anywhere = set().union(*cited.values())
    return {
        'implemented': len(implemented),
        'cited': (len(implemented & anywhere), len(implemented)),
        'by_layer': {name: len(implemented & found) for name, found in cited.items()},
        'manual': sorted(by_hand - anywhere),
        'not_cited': sorted(implemented - anywhere - by_hand),
    }


def build():
    code, states, api, req = code_measures(), state_measures(), api_measures(), requirement_measures()
    rows = []

    def row(measure, population, pair, note=''):
        covered, total = pair
        rows.append((measure, population, covered, total, pct(covered, total), note))

    row('Statement coverage', 'executable statements in booking/ (Python, server)', code['statement'], 'gate')
    if code['branch_enabled']:
        row('Branch coverage', 'branch outcomes in booking/', code['branch'])
    row('Function coverage', 'functions and methods in booking/', code['function'])
    s_cov = tuple(sum(v['states'][i] for v in states.values()) for i in (0, 1))
    t_cov = tuple(sum(v['transitions'][i] for v in states.values()) for i in (0, 1))
    row('State coverage', f'statuses in {len(MODELS)} state models (booking, waitlist, support, workshop)', s_cov)
    row('Transition coverage (0-switch)', f'allowed single status changes in the {len(MODELS)} models', t_cov)
    row('API operation coverage', 'documented operations, success status returned', api['operations'])
    row('API response coverage', 'documented (operation, status code) pairs received', api['responses'])
    row('Requirement citation coverage', 'implemented (✅) requirements cited in an automated test or check', req['cited'],
        f"trace, not proof; {len(req['manual'])} more checked by hand")

    md = ['## Coverage report (pytest run)', '',
          'Each line names what is counted and over what. None of these is "the" coverage; see '
          '`scripts/coverage_report.py` for the definitions and what is not measured.', '',
          '| Measure | Population | Covered | Total | % | |', '|---|---|---:|---:|---:|---|']
    md += [f'| {m} | {p} | {c} | {t} | {v:.1f} | {n} |' for m, p, c, t, v, n in rows]
    md += ['', '### State models', '', '| Model | States | Transitions | Not reached | Changes not in the model | Source |',
           '|---|---:|---:|---|---|---|']
    for entity, v in states.items():
        missed = ', '.join([f'state {s}' for s in v['missed_states']] + [f'{a}→{b}' for a, b in v['missed_transitions']]) or 'none'
        extra = ', '.join(f'{a}→{b}' for a, b in v['unmodelled']) or 'none'
        md.append(f"| {entity} | {v['states'][0]}/{v['states'][1]} | {v['transitions'][0]}/{v['transitions'][1]} | {missed} | {extra} | {v['source']} |")
    md += ['', f"Requirement citations by layer (of {req['implemented']} implemented): "
           + ', '.join(f'{k} {n}' for k, n in req['by_layer'].items()) + '.',
           f"Checked by hand only, as REQUIREMENTS.md records ({len(req['manual'])}): " + (', '.join(req['manual']) or 'none') + '.',
           f"Implemented requirements with neither ({len(req['not_cited'])}): " + (', '.join(req['not_cited']) or 'none') + '.',
           f"Functions never entered ({len(code['missed_functions'])}): " + (', '.join(code['missed_functions'][:15]) or 'none')
           + (' …' if len(code['missed_functions']) > 15 else '') + '.',
           f"Documented responses never received: {len(api['missed_responses'])} (full list in coverage-report.json).",
           '', 'Not measured here: planted-defect detection (an audit run on demand, negative-controls.yml), browser JavaScript coverage, '
           'data, timing, platform and usability coverage, and missing code (faults of omission).']
    data = {'measures': [{'measure': m, 'population': p, 'covered': c, 'total': t, 'percent': round(v, 2)} for m, p, c, t, v, _ in rows],
            'state_models': {e: {k: v for k, v in d.items()} for e, d in states.items()},
            'requirements_checked_by_hand': req['manual'], 'requirements_not_cited': req['not_cited'], 'functions_never_entered': code['missed_functions'],
            'responses_never_received': api['missed_responses']}
    return '\n'.join(md) + '\n', data, pct(*code['statement'])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--min-statement', type=float, default=None, help='fail when statement coverage is below this percentage')
    args = parser.parse_args()
    # Piped or saved output on Windows defaults to a code page without ✅ and →; printing would crash with exit code 1,
    # which reads as a failed gate.
    sys.stdout.reconfigure(encoding='utf-8')
    if not (REPORTS / 'coverage.json').exists():
        print(f'no {REPORTS / "coverage.json"}: run pytest with --cov=booking --cov-report=json:../reports/coverage.json first')
        return 1
    md, data, statement = build()
    (REPORTS / 'coverage-report.md').write_text(md, encoding='utf-8')
    (REPORTS / 'coverage-report.json').write_text(json.dumps(data, indent=2, default=list), encoding='utf-8')
    print(md)
    if args.min_statement is not None and statement < args.min_statement:
        print(f'Statement coverage of booking/ is {statement:.2f} %, below the gate of {args.min_statement:g} %.')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
