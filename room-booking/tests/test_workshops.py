"""Hackathon PRD acceptance criteria AC-02..AC-08 for the workshop seat desk (WS-01), and WS-03."""
from fastapi.testclient import TestClient

from booking.api import create_app
from .conftest import assert_error

ADA = {'sessionId': 'CT-101', 'attendeeAlias': 'Ada', 'requestKey': 'K1'}


def seats(client):
    return {s['id']: (s['activeCount'], s['remainingSeats']) for s in client.get('/sessions').json()['sessions']}


def test_ac02_sessions_on_fresh_reset(client):
    assert client.get('/sessions').json() == {'sessions': [
        {'id': 'CT-101', 'title': 'Catching Ghost Databases', 'capacity': 2, 'activeCount': 0, 'remainingSeats': 2},
        {'id': 'CT-102', 'title': 'Tests That Can Fail', 'capacity': 3, 'activeCount': 0, 'remainingSeats': 3}]}


def test_ac03_reserve_and_read_back(client):
    response = client.post('/reservations', json=ADA)
    assert response.status_code == 201
    r = response.json()
    assert {k: r[k] for k in ADA} == ADA and r['status'] == 'active' and r['id']
    assert client.get(f"/reservations/{r['id']}").json() == r
    assert seats(client)['CT-101'] == (1, 1)


def test_ac04_capacity(client):
    client.post('/reservations', json=ADA)
    client.post('/reservations', json={**ADA, 'attendeeAlias': 'Bob', 'requestKey': 'K2'})
    assert_error(client.post('/reservations', json={**ADA, 'attendeeAlias': 'Cy', 'requestKey': 'K3'}), 409, 'CAPACITY_FULL')
    assert seats(client)['CT-101'] == (2, 0)


def test_ac05_idempotency(client):
    first = client.post('/reservations', json=ADA).json()
    replay = client.post('/reservations', json={**ADA, 'attendeeAlias': '  Ada  '})
    assert replay.status_code == 200 and replay.json() == first
    assert_error(client.post('/reservations', json={**ADA, 'attendeeAlias': 'ada'}), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert_error(client.post('/reservations', json={**ADA, 'sessionId': 'CT-102'}), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert seats(client) == {'CT-101': (1, 1), 'CT-102': (0, 3)}


def test_ac06_cancellation(client):
    r = client.post('/reservations', json=ADA).json()
    cancelled = client.post(f"/reservations/{r['id']}/cancel", json={}).json()
    assert cancelled == r | {'status': 'cancelled'}
    assert client.post(f"/reservations/{r['id']}/cancel", json={}).json() == cancelled
    assert client.post('/reservations', json=ADA).json() == cancelled
    assert seats(client)['CT-101'] == (0, 2)


def test_ac08_invalid_input(client):
    probes = [
        client.post('/reservations', json={**ADA, 'sessionId': 'UNKNOWN'}),
        client.post('/reservations', json={**ADA, 'attendeeAlias': '   '}),
        client.post('/reservations', json={'sessionId': 'CT-101', 'attendeeAlias': 'Ada'}),
        client.post('/reservations', content=b'{broken', headers={'Content-Type': 'application/json'}),
        client.post('/reservations', json=['not', 'an', 'object']),
        client.post('/reservations/not-a-real-id/cancel', json={}),
        client.get('/reservations/not-a-real-id'),
    ]
    for response in probes:
        assert 400 <= response.status_code < 500 and response.json()['error'], response.text
    assert seats(client) == {'CT-101': (0, 2), 'CT-102': (0, 3)}


def test_ws03_workshop_api_can_require_sign_in(settings):
    settings.workshop_open_api = False
    with TestClient(create_app(settings)) as c:
        assert_error(c.get('/sessions'), 401, 'UNAUTHENTICATED')
        token = c.post('/api/v1/test/session', json={'username': 'ada'}).json()['apiToken']
        c.cookies.clear()
        assert c.get('/sessions', headers={'Authorization': f'Bearer {token}'}).status_code == 200
