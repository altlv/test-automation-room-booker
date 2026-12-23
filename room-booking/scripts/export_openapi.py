"""Write the published API contract, docs/openapi.json, from the app (API-02, API-11).

    python scripts/export_openapi.py          # write it
    python scripts/export_openapi.py --check  # exit 1 if the file is out of date

tests/test_contract.py fails when the file and the app disagree, so a change to a route or a response schema
must come with a regenerated file in the same commit.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from booking.api import create_app  # noqa: E402
from booking.config import Clock, Settings  # noqa: E402

OUT = ROOT / 'docs' / 'openapi.json'


def main():
    settings = Settings(data_dir=Path(tempfile.mkdtemp(prefix='openapi-')), clock=Clock(datetime(2027, 1, 4, tzinfo=timezone.utc)),
                        enable_test_api=True, run_scheduler=False, log_requests=False)
    text = json.dumps(create_app(settings).openapi(), indent=2, ensure_ascii=False) + '\n'
    if '--check' in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding='utf-8').replace('\r\n', '\n') != text:   # git may check it out with CRLF
            print('docs/openapi.json is out of date: run python scripts/export_openapi.py')
            return 1
        print('docs/openapi.json is up to date')
        return 0
    OUT.write_text(text, encoding='utf-8', newline='\n')
    print(f'wrote {OUT.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
