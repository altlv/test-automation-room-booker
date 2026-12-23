"""API-11: the OpenAPI response contract. conftest.py validates every response of every test against it; these tests
check the contract itself, cover the operations no other test calls, and prove the checker fails when it should."""
from datetime import timezone
import json
from pathlib import Path

import httpx
import pytest

from booking.contract import RESPONSES
from tests import contract_check
from tests.conftest import NOW, TUESDAY, booking

SPEC_FILE = Path(__file__).resolve().parent.parent / 'docs' / 'openapi.json'


# ---------- the contract document ----------
def test_api11_every_operation_has_a_response_contract_and_none_is_stale(client):
    spec = client.get('/openapi.json').json()
    operations = {(method, path) for path, ops in spec['paths'].items() for method in ops}
    assert operations == set(RESPONSES), {'undocumented': operations - set(RESPONSES), 'stale': set(RESPONSES) - operations}
    for path, ops in spec['paths'].items():
        for method, op in ops.items():
            assert 'default' in op['responses'] and '422' not in op['responses'], (method, path)
            assert any(code.startswith('2') for code in op['responses']), (method, path)


# API-02 (the OpenAPI document matches the implementation) and API-11.
def test_api11_published_spec_matches_the_app(client):
    """docs/openapi.json is the published contract. Regenerate it with `python scripts/export_openapi.py`."""
    assert SPEC_FILE.exists(), 'docs/openapi.json is missing: run python scripts/export_openapi.py'
    published = json.loads(SPEC_FILE.read_text(encoding='utf-8'))
    assert published == client.get('/openapi.json').json(), 'docs/openapi.json is out of date: run python scripts/export_openapi.py'


def test_api11_docs_page_shows_response_schemas(client):
    spec = client.get('/openapi.json').json()
    booking_schema = spec['paths']['/api/v1/bookings/{booking_id}']['get']['responses']['200']['content']['application/json']['schema']
    assert booking_schema == {'$ref': '#/components/schemas/Booking'}
    assert spec['components']['schemas']['Booking']['additionalProperties'] is False


# ---------- operations no other test calls (each response is validated by the conftest hook) ----------
def test_api11_notification_read_all_and_preferences(ada):
    assert ada.post('/me/notifications/read-all').status_code == 200
    prefs = ada.get('/me/notification-preferences')
    assert prefs.status_code == 200 and prefs.json()['preferences']


def test_api11_maintenance_list(fran):
    added = fran.post('/rooms/R-BOREAL/maintenance', json={'date': TUESDAY, 'start': '08:00', 'end': '09:00', 'reason': 'Projector'})
    assert added.status_code == 201, added.text
    listed = fran.get('/rooms/R-BOREAL/maintenance', params={'date': TUESDAY})
    assert listed.status_code == 200 and [m['id'] for m in listed.json()['maintenance']] == [added.json()['maintenance']['id']]


def test_api11_building_by_id(ada):
    response = ada.get('/buildings/B-HQ')
    assert response.status_code == 200 and response.json()['id'] == 'B-HQ'


def test_api11_series_by_id(ada):
    made = ada.post('/series', json=booking(date='2027-01-11', start='09:00', end='09:15', requestKey='contract-series',
                                            recurrence={'frequency': 'weekly', 'weekdays': [0], 'count': 2}))
    assert made.status_code == 201, made.text
    got = ada.get(f"/series/{made.json()['series']['id']}")
    assert got.status_code == 200 and len(got.json()['bookings']) == 2


def test_api11_test_clock_read(client):
    response = client.get('/api/v1/test/clock')
    assert response.status_code == 200 and response.json() == {'now': '2027-01-04T08:00+01:00', 'frozen': True}


def test_api11_versioned_workshop_routes(client):
    assert client.get('/api/v1/sessions').status_code == 200
    made = client.post('/api/v1/reservations', json={'sessionId': 'CT-101', 'attendeeAlias': 'Ada', 'requestKey': 'contract-1'})
    assert made.status_code == 201, made.text
    rid = made.json()['id']
    assert client.get(f'/api/v1/reservations/{rid}').status_code == 200
    assert client.post(f'/api/v1/reservations/{rid}/cancel').json()['status'] == 'cancelled'


def test_api07_e16_reservation_created_at_is_utc_from_the_app_clock(client):
    made = client.post('/reservations', json={'sessionId': 'CT-101', 'attendeeAlias': 'Bo', 'requestKey': 'contract-2'})
    assert made.status_code == 201, made.text
    assert made.json()['createdAt'] == NOW.astimezone(timezone.utc).isoformat(timespec='seconds')   # 2027-01-04T07:00:00+00:00


def test_api11_private_booking_seen_by_another_user_has_no_detail_fields(ada, bo):
    made = ada.post('/bookings', json=booking(private=True, requestKey='contract-private'))
    assert made.status_code == 201, made.text
    seen = bo.get(f"/bookings/{made.json()['id']}").json()
    assert not {'title', 'attendees', 'requestKey', 'cancelNote'} & set(seen)


# ---------- the checker can fail: one test per kind of break ----------
def fake(method, path, status, body=None, ctype='application/json', text=None):
    content = text.encode() if text is not None else json.dumps(body).encode()
    return httpx.Response(status, content=content, headers={'content-type': ctype},
                          request=httpx.Request(method, f'http://testserver{path}'))


def good_booking(client, ada):
    return ada.post('/bookings', json=booking(requestKey='contract-good')).json()


@pytest.mark.parametrize('break_it, message', [
    (lambda b: b | {'internalNote': 'x'}, 'Additional properties are not allowed'),
    (lambda b: {k: v for k, v in b.items() if k != 'status'}, "'status' is a required property"),
    (lambda b: b | {'attendeeCount': '4'}, "is not of type 'integer'"),
    (lambda b: b | {'status': 'deleted'}, 'is not one of'),
    (lambda b: b | {'date': '05/01/2027'}, 'does not match'),
    (lambda b: b | {'createdAt': '2027-01-04T07:00:00'}, 'does not match'),
    # a private booking's details leaking one at a time: attendees without the title
    (lambda b: {k: v for k, v in b.items() if k != 'title'}, "'title' is a dependency"),
])
def test_api11_checker_rejects_a_broken_body(client, ada, break_it, message):
    body = good_booking(client, ada)
    contract_check.check(fake('GET', f"/api/v1/bookings/{body['id']}", 200, body))       # the real body passes
    with pytest.raises(contract_check.ContractError, match=message):
        contract_check.check(fake('GET', f"/api/v1/bookings/{body['id']}", 200, break_it(body)))


def test_api11_checker_rejects_an_undocumented_status(client, ada):
    body = good_booking(client, ada)
    with pytest.raises(contract_check.ContractError, match='status 202 is not documented'):
        contract_check.check(fake('POST', '/api/v1/bookings', 202, body))


def test_api11_checker_rejects_an_error_without_the_error_body():
    with pytest.raises(contract_check.ContractError, match="'error' is a required property"):
        contract_check.check(fake('GET', '/api/v1/rooms/R-NOPE', 404, {'detail': 'Not Found'}))
    with pytest.raises(contract_check.ContractError, match='must be application/json'):
        contract_check.check(fake('GET', '/api/v1/nope', 404, ctype='text/html', text='<h1>Not found</h1>'))


def test_api11_checker_rejects_a_wrong_content_type():
    with pytest.raises(contract_check.ContractError, match='content type'):
        contract_check.check(fake('GET', '/api/v1/metrics', 200, ctype='application/json', body={}))


def test_api11_checker_rejects_success_from_an_undocumented_api_path():
    with pytest.raises(contract_check.ContractError, match='does not document'):
        contract_check.check(fake('GET', '/api/v1/secret-admin', 200, {}))
