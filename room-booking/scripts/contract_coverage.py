"""Which documented API operations did the pytest run exercise? (API-11)

Each pytest process writes the (method, path, status) triples it saw to reports/contract/ (see tests/contract_check.py).
This merges them and exits 1 when a documented operation never returned a success status, so an endpoint cannot
quietly lose its last test. Run it after pytest:

    python -m pytest && python scripts/contract_coverage.py
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT.parent / 'reports' / 'contract'


def main():
    spec = json.loads((ROOT / 'docs' / 'openapi.json').read_text(encoding='utf-8'))
    files = sorted(REPORTS.glob('contract-seen-*.json'))
    if not files:
        print(f'no contract reports in {REPORTS}: run pytest first')
        return 1
    seen = {tuple(item) for f in files for item in json.loads(f.read_text(encoding='utf-8'))}
    rows, missing = [], []
    for path, operations in spec['paths'].items():
        for method, operation in operations.items():
            documented = sorted(c for c in operation['responses'] if c != 'default')
            got = sorted({s for m, p, s in seen if m == method.upper() and p == path})
            ok = any(200 <= s < 300 for s in got)
            rows.append((method.upper(), path, documented, got))
            if not ok:
                missing.append(f'{method.upper()} {path}')
    total = len(rows)
    print(f'{total - len(missing)} of {total} documented operations returned a success response in this run')
    statuses = {s for _, _, _, got in rows for s in got}
    print(f'status codes seen: {sorted(statuses)}')
    for item in missing:
        print(f'  never succeeded: {item}')
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
