"""Checks one HTTP response against the published OpenAPI contract (API-11).

conftest.py attaches `check` to every TestClient, so every response any pytest test receives is validated, not only the
ones in test_contract.py. A response breaks the contract when:
  - its status is a success status the operation does not document (for example 200 where only 201 is documented);
  - its body does not match the documented schema (a missing field, a wrong type, or an extra field: objects are closed);
  - it is an error (4xx/5xx) without the Error body, including errors from unknown /api paths;
  - its content type is not the documented one.
Paths outside the API (the page, /static, /docs, /openapi.json, the calendar feed) are not part of the contract.
"""
import json
import os
from pathlib import Path
import re
import tempfile

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

API = '/api/v1'
OUTSIDE = ('/static/', '/docs', '/redoc', '/openapi.json', '/calendar/')
_state = {}
SEEN = set()          # (METHOD, path template, status) that kept the contract, for scripts/contract_coverage.py


class ContractError(AssertionError):
    pass


def spec():
    if 'spec' not in _state:
        from datetime import datetime, timezone
        from booking.api import create_app
        from booking.config import Clock, Settings
        settings = Settings(data_dir=Path(tempfile.mkdtemp(prefix='contract-')), log_requests=False, run_scheduler=False,
                            clock=Clock(datetime(2027, 1, 4, tzinfo=timezone.utc)), enable_test_api=True)
        document = create_app(settings).openapi()
        resource = Resource.from_contents({**document, '$schema': 'https://json-schema.org/draft/2020-12/schema'})
        _state.update(spec=document, registry=Registry().with_resource('urn:openapi', resource), validators={}, routes=[
            (method.upper(), template, re.compile('^' + re.sub(r'\\\{[^/]+?\\\}', '[^/]+', re.escape(template)) + '$'))
            for template, operations in document['paths'].items() for method in operations])
    return _state['spec']


def _find(method, path):
    spec()
    for m, template, pattern in _state['routes']:
        if m == method and pattern.match(path):
            return template
    return None


def _validate(pointer, body, where):
    """Validate against the schema at a JSON pointer into the spec, so '#/components/...' references resolve."""
    validator = _state['validators'].get(pointer)
    if validator is None:
        validator = Draft202012Validator({'$ref': 'urn:openapi#' + pointer}, registry=_state['registry'])
        _state['validators'][pointer] = validator
    errors = sorted(validator.iter_errors(body), key=lambda e: list(e.absolute_path))
    if errors:
        lines = [f"  at {'/'.join(map(str, e.absolute_path)) or '(body)'}: {e.message[:300]}" for e in errors[:8]]
        raise ContractError(f'{where} breaks the API contract:\n' + '\n'.join(lines))


def _escape(part):
    return part.replace('~', '~0').replace('/', '~1')


def _schema_pointer(template, method, status):
    return '/' + '/'.join(_escape(p) for p in ('paths', template, method, 'responses', status, 'content', 'application/json', 'schema'))


def check(response):
    request = response.request
    method, path = request.method, request.url.path
    if path == '/' or path.startswith(OUTSIDE) or method in ('HEAD', 'OPTIONS'):
        return
    full = path if path.startswith(API) else API + path            # unversioned aliases share the /api/v1 contract
    template = _find(method, full)
    status = response.status_code
    where = f'{method} {path} -> {status}'
    ctype = response.headers.get('content-type', '').split(';')[0].strip()
    if template is None:
        if status < 400 and path.startswith(API):
            raise ContractError(f'{where}: success from an /api path the spec does not document')
        if status < 400:
            return              # a non-API path (for example /health on the page server) is not in the contract
    response.read()
    if status >= 400:
        if ctype != 'application/json':
            raise ContractError(f'{where}: an error must be application/json with the Error body, got {ctype!r}')
        documented = template and str(status) in spec()['paths'][template][method.lower()]['responses']
        pointer = _schema_pointer(template, method.lower(), str(status)) if documented else '/components/schemas/Error'
        _validate(pointer, response.json(), where)
        SEEN.add((method, template or '(unknown)', status))
        return
    documented = spec()['paths'][template][method.lower()]['responses'].get(str(status))
    if documented is None:
        raise ContractError(f'{where}: status {status} is not documented for {method} {template}')
    media = documented['content']
    if ctype not in media:
        raise ContractError(f'{where}: content type {ctype!r} is not documented (expected one of {sorted(media)})')
    if ctype == 'application/json':
        _validate(_schema_pointer(template, method.lower(), str(status)), response.json(), where)
    SEEN.add((method, template, status))             # only responses that kept the contract count as coverage


def write_seen(directory, worker):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f'contract-seen-{worker}.json').write_text(json.dumps(sorted(SEEN)), encoding='utf-8')


def report_dir():
    # Outside room-booking/ on purpose: tools/verify.py fails if the app folder changes during its run, and parallel
    # workers finish (and write this) while another worker runs it.
    return Path(os.environ.get('CONTRACT_REPORT_DIR', Path(__file__).resolve().parents[2] / 'reports' / 'contract'))
