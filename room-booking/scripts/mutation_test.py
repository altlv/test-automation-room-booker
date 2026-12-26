"""Mutation testing of booking/: how many randomly generated bugs do the pytest tests notice?

    python scripts/mutation_test.py --sample 240 --seed 1        (about 20 minutes on 12 cores)

An audit of the tests, started by hand; nothing runs it for you, and it never touches your files: every bug is made in a
temporary copy. A script picks the bugs at random from all it can make (a comparison moved by one, "and" for "or", a
condition turned round, a number off by one, a line removed, a changed operator inside SQL, ...), so nobody can choose
bugs the tests happen to catch. For each bug, every test that runs the changed line is run, and then the tests
that start the app as its own process; no other test can notice it. A line that runs while the app loads gets the whole
suite. What passes all that has survived: a gap in the tests, or a change that makes no difference to any user.

The score is a sample, so it comes with a 95 % interval (Wilson). Results go to reports/mutation/ at the repository root.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

APP = Path(__file__).resolve().parent.parent
REPO = APP.parent
OUT = REPO / 'reports' / 'mutation'
SKIP_KEYWORDS = {'examples', 'tags', 'description', 'title', 'summary', 'openapi_extra'}      # documentation, not behaviour
COMPARE = {ast.Lt: '<=', ast.LtE: '<', ast.Gt: '>=', ast.GtE: '>', ast.Eq: '!=', ast.NotEq: '==', ast.In: 'not in',
           ast.NotIn: 'in', ast.Is: 'is not', ast.IsNot: 'is'}
SQL = re.compile(r'\b(SELECT|UPDATE|DELETE|INSERT)\b|\b(AND|WHERE|ORDER BY)\b')
SQL_SWAPS = [(r'(?<![<>!])<(?![=>])', '<='), (r'(?<![<>!])>(?!=)', '>='), (r'<=', '<'), (r'>=', '>'), (r'(?<![<>!])=(?!=)', '!='),
             (r'\bAND\b', 'OR'), (r'\bOR\b', 'AND'), (r'\bNOT IN\b', 'IN'), (r'\bDESC\b', 'ASC'), (r'\+ 1\b', '+ 2')]


def mutants_of(path: Path):
    source = path.read_text(encoding='utf-8')
    lines = source.split('\n')
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)

    def offset(line, col):                                   # ast columns are UTF-8 bytes
        return starts[line - 1] + len(lines[line - 1].encode()[:col].decode())

    found = []

    def add(node, new, kind):
        a, b = offset(node.lineno, node.col_offset), offset(node.end_lineno, node.end_col_offset)
        if source[a:b] != new:
            found.append({'file': path.name, 'line': node.lineno, 'start': a, 'end': b, 'new': new, 'kind': kind, 'old': source[a:b]})

    def text(node):
        return ast.get_source_segment(source, node)

    def visit(node, in_function=False):
        if isinstance(node, ast.keyword) and node.arg in SKIP_KEYWORDS:
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in node.body[1:] if ast.get_docstring(node) else node.body:
                visit(child, True)
            return                                           # decorators, defaults and annotations are declarations
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            add(node, f'{text(node.left)} {COMPARE[type(node.ops[0])]} {text(node.comparators[0])}', 'comparison')
        elif isinstance(node, ast.BoolOp):
            word = ' or ' if isinstance(node.op, ast.And) else ' and '
            add(node, '(' + word.join(f'({text(v)})' for v in node.values) + ')', 'and/or')
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            add(node, f'bool({text(node.operand)})', 'not removed')
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            sign = '-' if isinstance(node.op, ast.Add) else '+'
            if not any(isinstance(s, (ast.JoinedStr, ast.List, ast.Tuple)) or isinstance(s, ast.Constant) and isinstance(s.value, str)
                       for s in (node.left, node.right)):
                add(node, f'({text(node.left)} {sign} {text(node.right)})', 'plus/minus')
        elif isinstance(node, ast.Constant) and in_function and type(node.value) is int:
            add(node, str(node.value + 1), 'number')
        elif isinstance(node, ast.Constant) and in_function and type(node.value) is bool:
            add(node, str(not node.value), 'true/false')
        elif isinstance(node, (ast.Constant, ast.JoinedStr)) and SQL.search(text(node) or ''):
            piece = text(node)
            if not isinstance(node, ast.Constant) or isinstance(node.value, str):
                for pattern, new in SQL_SWAPS:
                    for m in re.finditer(pattern, piece):
                        add(node, piece[:m.start()] + new + piece[m.end():], 'SQL')
            return
        if isinstance(node, (ast.If, ast.IfExp, ast.While)) and not isinstance(node.test, (ast.Compare, ast.UnaryOp)):
            add(node.test, f'(not ({text(node.test)}))', 'condition turned round')
        if in_function and isinstance(node, ast.Raise):
            add(node, 'pass', 'refusal removed')
        if in_function and isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            add(node, 'pass', 'call removed')
        if in_function and isinstance(node, ast.Return) and node.value is not None and not isinstance(node.value, ast.Constant):
            add(node, 'return None', 'returns nothing')
        for child in ast.iter_child_nodes(node):
            visit(child, in_function)

    visit(ast.parse(source))
    good = []
    for m in found:
        try:
            ast.parse(source[:m['start']] + m['new'] + source[m['end']:])
            good.append(m)
        except SyntaxError:
            pass
    return good


def wilson(k, n):
    if not n:
        return 0.0, 1.0
    z, p = 1.96, k / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (mid - half) / (1 + z * z / n), (mid + half) / (1 + z * z / n)


def copy_repo(target: Path):
    ignore = shutil.ignore_patterns('node_modules', '.git', '.venv', 'reports', '.state', '__pycache__', '.features-gen', 'architecture', 'tour')
    shutil.copytree(REPO, target, ignore=ignore)
    (target / 'reports').mkdir(exist_ok=True)


def pytest(root: Path, args, timeout):
    env = os.environ | {'PYTHONDONTWRITEBYTECODE': '1', 'TMP': str(root), 'TEMP': str(root), 'TMPDIR': str(root)}
    try:
        run = subprocess.run([sys.executable, '-m', 'pytest', '-x', '-q', '--no-header', '-p', 'no:randomly', '--basetemp', str(root / 'pt'), *args],
                             cwd=root / 'room-booking', env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired:
        return 'timeout', ''
    first = re.search(r'^(?:FAILED|ERROR) (\S+)', run.stdout, re.M)
    if run.returncode == 0:
        return 'passed', ''
    return ('failed', first[1] if first else 'collection error')


SLOW = ('test_no_operation_answers_500', 'test_every_request_the_security_scan')       # run these last
OWN_PROCESS = ['tests/test_process.py', 'tests/test_scripts.py']


def tests_per_line(root: Path, workers: int):
    """Which tests run which line, from one coverage run with a context per test.

    COVERAGE_CORE=pytrace matters: the faster core that Python 3.14 uses by default records only the first test that
    reaches a line, so almost every relevant test would be skipped and the score would come out far too low.
    """
    app = root / 'room-booking'
    data = root / 'ctx.coverage'
    subprocess.run([sys.executable, '-m', 'pytest', '-q', '-n', str(workers), '--cov=booking', '--cov-context=test', '--cov-report=',
                    *(f'--ignore={t}' for t in OWN_PROCESS)], cwd=app, env=os.environ | {'COVERAGE_FILE': str(data), 'COVERAGE_CORE': 'pytrace'}, check=True, capture_output=True)
    import coverage
    cov = coverage.CoverageData(str(data))
    cov.read()
    result = {}
    for f in cov.measured_files():
        for line, contexts in cov.contexts_by_lineno(f).items():
            result[(Path(f).name, line)] = sorted({c.split('|')[0] for c in contexts if c}, key=lambda t: (any(s in t for s in SLOW), t))
    if max(map(len, result.values()), default=0) < 100:       # creating the database alone runs in hundreds of tests
        sys.exit('Coverage did not record every test per line, so the right tests cannot be chosen.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sample', type=int, default=240)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()
    everything = [m for p in sorted((APP / 'booking').glob('*.py')) for m in mutants_of(p)]
    chosen = random.Random(args.seed).sample(everything, min(args.sample, len(everything)))
    print(f'{len(everything)} possible bugs; testing {len(chosen)} picked at random (seed {args.seed}), {args.workers} at a time', flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix='mutation-'))
    began = time.time()
    try:
        roots = queue.Queue()
        for i in range(args.workers):
            copy_repo(base / f'w{i}')
            roots.put(base / f'w{i}')
        first = base / 'w0'
        status, where = pytest(first, ['-n', str(args.workers)], 600)
        if status != 'passed':
            sys.exit(f'The tests do not pass on the unchanged code ({status} {where}), so a score would mean nothing.')
        lines = tests_per_line(first, args.workers)
        print(f'Unchanged code: all tests pass. Setup took {time.time() - began:.0f} s.', flush=True)

        def try_one(m):
            root = roots.get()
            target = root / 'room-booking' / 'booking' / m['file']
            original = target.read_text(encoding='utf-8')
            try:
                target.write_text(original[:m['start']] + m['new'] + original[m['end']:], encoding='utf-8')
                tests = lines.get((m['file'], m['line']), [])
                m['testsOnLine'] = len(tests)
                if tests:
                    listing = root / 'tests.txt'               # too many names for a Windows command line
                    listing.write_text('\n'.join(tests), encoding='utf-8')
                    status, where = pytest(root, [f'@{listing}'], 300)
                    if status == 'passed':
                        status, where = pytest(root, OWN_PROCESS, 300)
                else:
                    status, where = pytest(root, [], 600)
                if status == 'timeout':                        # slow is not the same as noticed: ask again, whole suite, ample time
                    status, where = pytest(root, [], 1800)
                m['result'], m['noticedBy'] = ('survived' if status == 'passed' else status), where
            finally:
                target.write_text(original, encoding='utf-8')
                roots.put(root)
            if m['result'] == 'survived':
                print(f"SURVIVED {m['file']}:{m['line']} [{m['kind']}] {' '.join(m['old'].split())[:90]}  ->  {' '.join(m['new'].split())[:90]}", flush=True)
            return m
        with ThreadPoolExecutor(args.workers) as pool:
            done = list(pool.map(try_one, chosen))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    noticed = sum(m['result'] != 'survived' for m in done)
    low, high = wilson(noticed, len(done))
    summary = {'seed': args.seed, 'possible': len(everything), 'tested': len(done), 'noticed': noticed, 'timeouts': sum(m['result'] == 'timeout' for m in done),
               'score': round(noticed / len(done), 4), 'interval95': [round(low, 4), round(high, 4)], 'seconds': round(time.time() - began),
               'python': sys.version.split()[0], 'platform': sys.platform}
    (OUT / f'mutation-seed{args.seed}.json').write_text(json.dumps({'summary': summary, 'mutants': done}, indent=1), encoding='utf-8')
    print(json.dumps(summary))
    print(f'Noticed {noticed} of {len(done)} random bugs: {noticed / len(done):.1%} (95 % interval {low:.1%} to {high:.1%})')


if __name__ == '__main__':
    main()
