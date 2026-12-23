from datetime import datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from booking.api import create_app  # noqa: E402
from booking.config import Clock, Settings  # noqa: E402
from booking.db import Store  # noqa: E402
from tests import contract_check, state_log  # noqa: E402

# Monday 4 January 2027, 08:00 in Harbour HQ (Europe/Berlin). Tests never depend on the real clock.
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=ZoneInfo('Europe/Berlin'))
MONDAY, TUESDAY, WEDNESDAY, SATURDAY = '2027-01-04', '2027-01-05', '2027-01-06', '2027-01-09'


@pytest.fixture(autouse=True)
def api_contract(monkeypatch):
    """API-11: every response any test receives through a TestClient is checked against the OpenAPI contract."""
    original = TestClient.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.event_hooks['response'].append(contract_check.check)
    monkeypatch.setattr(TestClient, '__init__', init)


def pytest_sessionstart(session):
    if not hasattr(session.config, 'workerinput'):          # the main process, before any worker starts
        for old in contract_check.report_dir().glob('contract-seen-*.json'):
            old.unlink()
        for old in state_log_dir().glob('state-seen-*.json'):
            old.unlink()


def pytest_sessionfinish(session):
    worker = getattr(session.config, 'workerinput', {}).get('workerid', 'main')
    contract_check.write_seen(contract_check.report_dir(), worker)
    state_log.write_seen(state_log_dir(), worker)


def state_log_dir():
    return contract_check.report_dir().parent / 'coverage'


@pytest.fixture
def settings(tmp_path):
    s = Settings(data_dir=tmp_path / 'state', clock=Clock(NOW), enable_test_api=True, run_scheduler=False,
                 log_requests=False, password_iterations=1000, allowed_hosts=('testserver', '127.0.0.1', 'localhost'))
    Store(s).reset()
    state_log.install(s.db_path)          # state-transition coverage, see tests/state_log.py
    yield s
    state_log.collect(s.db_path)


class Api:
    """A TestClient bound to one user's API token (or anonymous)."""

    def __init__(self, client, token=None):
        self.client, self.headers = client, {'Authorization': f'Bearer {token}'} if token else {}

    def __getattr__(self, method):
        def call(path, **kwargs):
            headers = {**self.headers, **kwargs.pop('headers', {})}
            if not path.startswith('/api/v1') and not path.startswith(('/sessions', '/reservations', '/calendar', '/static', '/docs', '/openapi')) and path != '/':
                path = '/api/v1' + path
            return getattr(self.client, method)(path, headers=headers, **kwargs)
        return call


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def as_user(client):
    cache = {}

    def make(username):
        if username not in cache:
            response = client.post('/api/v1/test/session', json={'username': username})
            assert response.status_code == 200, response.text
            client.cookies.clear()
            cache[username] = Api(client, response.json()['apiToken'])
        return cache[username]
    return make


@pytest.fixture
def ada(as_user):
    return as_user('ada')


@pytest.fixture
def bo(as_user):
    return as_user('bo')


@pytest.fixture
def cy(as_user):
    return as_user('cy')


@pytest.fixture
def fran(as_user):
    return as_user('fran')


@pytest.fixture
def aud(as_user):
    return as_user('aud')


@pytest.fixture
def anon(client):
    return Api(client)


def booking(**overrides):
    body = {'roomId': 'R-BOREAL', 'title': 'Planning', 'attendeeCount': 4, 'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'requestKey': 'K1'}
    body.update(overrides)
    return body


def assert_error(response, status, code=None):
    assert response.status_code == status, response.text
    error = response.json()['error']
    assert error['message'] and error['requestId']
    if code:
        assert error['code'] == code, error
    return error


def set_clock(client, when):
    response = client.post('/api/v1/test/clock', json={'now': when})
    assert response.status_code == 200, response.text


def run_job(client, name):
    response = client.post(f'/api/v1/test/jobs/{name}/run')
    assert response.status_code == 200, response.text
    return response.json()['changed']


def outbox(client, **params):
    return client.get('/api/v1/test/outbox', params=params).json()['notifications']
