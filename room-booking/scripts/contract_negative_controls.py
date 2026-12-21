"""Prove the API contract check can fail (API-11): plant each defect below in the app, run the pytest suite, and expect
it to go red because of the contract check. The app file is restored after each defect, also when the run is stopped.

    python scripts/contract_negative_controls.py            # all defects
    python scripts/contract_negative_controls.py room-capacity-renamed

Exit 0 when every defect was caught by the contract check, 1 otherwise, 2 when the unchanged code does not pass.
Don't edit app files while it runs. The browser and BDD suites have their own script: e2e/scripts/negative-controls.mjs.
"""
from pathlib import Path
import subprocess
import sys

APP = Path(__file__).resolve().parent.parent
DEFECTS = [
    dict(id='private-booking-leaks-attendees', file='booking/bookings.py',
         what="someone else's private booking shows its attendee list (BK-09)",
         find="    if not row['private'] or can_see_details(actor, row, attendees):",
         to="    data['attendees'] = []\n    if not row['private'] or can_see_details(actor, row, attendees):"),
    dict(id='room-capacity-renamed', file='booking/rooms.py', what='a room field is renamed without telling clients',
         find="'capacity': row['capacity'],", to="'seats': row['capacity'],"),
    dict(id='error-loses-request-id', file='booking/api.py', what='error bodies stop carrying the request ID (API-05)',
         find="        body['error']['requestId'] = getattr(request.state, 'request_id', None)\n", to=''),
    dict(id='workshop-time-without-zone', file='booking/workshops.py', what='reservation times lose their offset (API-07, E-16)',
         find='iso_utc(self.clock.now())', to="self.clock.now().strftime('%Y-%m-%dT%H:%M:%S')"),
]


def run_suite():
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:randomly', '--no-header'], cwd=APP,
                            capture_output=True, text=True, timeout=1200)
    return result.returncode, result.stdout


def main(names):
    chosen = [d for d in DEFECTS if d['id'] in names] if names else DEFECTS
    unknown = set(names) - {d['id'] for d in DEFECTS}
    if unknown:
        print(f'unknown defect(s): {", ".join(sorted(unknown))}')
        return 1
    code, out = run_suite()
    if code != 0:
        print('BASELINE FAILED: the unchanged code does not pass, so nothing can be learned. ' + out.strip().splitlines()[-1])
        return 2
    missed = []
    for defect in chosen:
        path = APP / defect['file']
        original = path.read_bytes()
        crlf = b'\r\n' in original
        text = original.decode().replace('\r\n', '\n')
        if text.count(defect['find']) != 1:
            print(f"{defect['id']}: the code to break was not found once in {defect['file']}; update this script")
            return 1
        changed = text.replace(defect['find'], defect['to'])
        try:
            path.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode())
            code, out = run_suite()
        finally:
            path.write_bytes(original)
        by_contract = 'breaks the API contract' in out or 'ContractError' in out
        summary = out.strip().splitlines()[-1] if out.strip() else ''
        verdict = 'caught by the contract check' if code != 0 and by_contract else 'caught, but not by the contract' if code else 'MISSED'
        print(f"{defect['id']}: {verdict} ({defect['what']}) - {summary}")
        if not (code != 0 and by_contract):
            missed.append(defect['id'])
    print(f'{len(chosen) - len(missed)} of {len(chosen)} defects caught by the contract check')
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
