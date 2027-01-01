"""Vetting (VETTING.md): sets up the three reviews of a risky change, and checks that a risky change has a record of them.

  python scripts/vetting.py prepare --area "who may book for others" --out ../../review
        makes three folders outside the repository, each with only what its reviewer may see, and a BRIEF.md in each; then runs
        two throwaway copies of the app for them (demo data, clock frozen) until Ctrl+C
  python scripts/vetting.py check --base origin/main
        fails when files listed in RISKY changed since --base and VETTING.md has no new record with the reviewers' findings
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

APP = Path(__file__).resolve().parent.parent
REPO = APP.parent
# Permissions, sign-in, privacy, deleting, the database: the files that decide them.
RISKY = tuple(f'room-booking/booking/{name}.py' for name in ('api', 'audit', 'bookings', 'calendar_export', 'db', 'model', 'security', 'users'))
REPORT = """
## Rules

- Read nothing but this folder: what you are not given is left out on purpose. Change no file of the project; helper scripts
  belong in `notes/` here. Contact nothing but the address above, if there is one. Start and stop no servers. No load tests.
- Report only what you reproduced, with the exact steps. "Nothing found" is a valid answer. Do not pad.

## Report, at most 700 words

1. FINDINGS, most serious first: the rule, the steps, what you expected, what happened, what it means for a person.
2. UNCLEAR or SUSPECTED, marked as such.
3. TRIED AND HELD, one line each.
4. NOT CHECKED.
"""
RUNNING = """The app runs at {url} (API under /api/v1, docs at /docs). Fictional data, clock frozen at Monday 2027-01-04 08:00
Berlin; create, change and cancel freely. People: ada, bo (employees), cy (assistant, books for ada), fran (facility admin), aud
(auditor); password `<username>-demo-pass`."""
BRIEFS = {
    'requirements': """# Reviewer: requirements

Area: **{area}**, and nothing else. Does the running app do what was agreed, on the pages as well as in the API?

You have REQUIREMENTS.md and the running app, not the code or the tests. {running}
The test API under /api/v1/test resets the data, moves the clock and shows the messages sent.
Use a real browser for the pages; what a person sees and gets there matters most.
""",
    'attacker': """# Reviewer: attacker

Area: **{area}**, and nothing else. How could someone get in, see too much, do what they may not, hide what they did, or break it?

You have REQUIREMENTS.md, the code (`booking/`, `static/`) and the running app, not the tests. {running}
Give file and line for each finding. No generic hardening advice. Think of data stored before the newest rules, too.
""",
    'sceptic': """# Reviewer: test sceptic

Area: **{area}**, and nothing else. What could break here without any test failing?

You have REQUIREMENTS.md and the tests (`tests/`, `e2e/`), not the code. For each rule, on the server and on the pages, find the
test that would fail if it broke, and read its assertions, not its title. Report the concrete fault, the nearest test, and why
that test would still pass. Also list tests whose title promises more than they check.
""",
}
SEES = {'requirements': (), 'attacker': ('booking', 'static'), 'sceptic': ('tests', 'e2e/tests', 'e2e/features', 'e2e/steps', 'e2e/support')}


def requirements_only(text: str) -> str:
    """Without the history and the open questions: they would tell the reviewers what the author already knows."""
    return re.split(r'^## 8\. ', text, flags=re.M)[0]


def prepare(area: str, out: Path, port: int) -> dict[str, str]:
    """The three folders. Returns the address each running app will have."""
    if out.exists():
        raise SystemExit(f'{out} exists already; choose a new folder')
    if out.resolve().is_relative_to(REPO):
        raise SystemExit('--out must be outside the repository, or the reviewers can see all of it')
    urls = {'requirements': f'http://127.0.0.1:{port}', 'attacker': f'http://127.0.0.1:{port + 1}'}
    for who, folders in SEES.items():
        (out / who / 'notes').mkdir(parents=True)
        for folder in folders:
            shutil.copytree(APP / folder, out / who / folder, ignore=shutil.ignore_patterns('__pycache__', 'node_modules'))
        (out / who / 'REQUIREMENTS.md').write_text(requirements_only((APP / 'REQUIREMENTS.md').read_text(encoding='utf-8')), encoding='utf-8')
        running = RUNNING.format(url=urls[who]) if who in urls else ''
        (out / who / 'BRIEF.md').write_text(BRIEFS[who].format(area=area, running=running) + REPORT, encoding='utf-8')
    # The apps run from a copy, so that work going on in the project does not change what is being reviewed.
    for name in ('booking', 'static', 'docs'):
        shutil.copytree(APP / name, out / 'app' / name, ignore=shutil.ignore_patterns('__pycache__'))
    for name in ('run.py', 'seed.json'):
        shutil.copy(APP / name, out / 'app' / name)
    return urls


def serve(out: Path, urls: dict[str, str]) -> None:
    servers = []
    try:
        for who, url in urls.items():
            env = {**os.environ, 'HOST': '127.0.0.1', 'PORT': url.rsplit(':', 1)[1], 'DATA_DIR': str(out / f'data-{who}'),
                   'APP_NOW': '2027-01-04T08:00', 'ENABLE_TEST_API': '1' if who == 'requirements' else '0'}
            subprocess.run([sys.executable, 'run.py', '--reset', '--profile', 'demo'], cwd=out / 'app', env=env, check=True)
            servers.append(subprocess.Popen([sys.executable, 'run.py'], cwd=out / 'app', env=env))
        print('Give each reviewer its folder and its BRIEF.md. Ctrl+C stops both apps.', flush=True)
        for server in servers:
            server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for server in servers:
            server.terminate()


def records(text: str) -> list[tuple[str, str]]:
    """(title, answer to question 9) of each record, newest first."""
    found = []
    for record in re.split(r'^### ', text.partition('\n## Records')[2], flags=re.M)[1:]:
        answer = re.search(r'^\| 9 \| ?(.*?) ?\|$', record, re.M)
        found.append((record.split('\n', 1)[0].strip(), answer.group(1) if answer else ''))
    return found


def missing_review(changed: list[str], before: str, now: str) -> str | None:
    """What is wrong, or None. `before` and `now` are VETTING.md at the base and here."""
    risky = [f for f in changed if f in RISKY]
    if not risky:
        return None
    known = set(records(before))          # a review added to a record that was there already counts as well
    new = [r for r in records(now) if r not in known]
    if not new:
        return f'{", ".join(risky)} changed, and VETTING.md has no new record. A change to these files needs the three reviewers.'
    title, answer = new[0]               # the newest: an earlier review says nothing about what changed after it
    if not answer or answer.startswith(('Not done', 'Not risky')):
        return f'{", ".join(risky)} changed, but the newest record in VETTING.md does not say what the three reviewers found: {title}'
    return None


def check(base: str) -> int:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(['git', *args], cwd=REPO, capture_output=True, text=True, encoding='utf-8')
    diff = git('diff', '--name-only', base)
    if diff.returncode:
        print(f'Cannot compare with {base}: {diff.stderr.strip()}')
        return 2
    problem = missing_review(diff.stdout.split('\n'), git('show', f'{base}:room-booking/VETTING.md').stdout,
                             (APP / 'VETTING.md').read_text(encoding='utf-8'))
    print(problem or f'Vetting: nothing missing since {base}')
    return 1 if problem else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('prepare')
    p.add_argument('--area', required=True)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--port', type=int, default=8791)
    c = commands.add_parser('check')
    c.add_argument('--base', default='origin/main')
    args = parser.parse_args()
    if args.command == 'check':
        return check(args.base)
    serve(args.out, prepare(args.area, args.out, args.port))
    return 0


if __name__ == '__main__':
    sys.exit(main())
