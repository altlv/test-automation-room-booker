"""NFR: whatever a caller sends, the answer is a clear refusal, never a 500 (E-22). Found by fuzzing for the ZAP scan."""
import copy
from pathlib import Path
import sys
from urllib.parse import quote

from fastapi.testclient import TestClient
import pytest

from .conftest import MONDAY, assert_error, booking

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

SERIES = {'roomId': 'R-ATLAS', 'title': 'Stand-up', 'attendeeCount': 2, 'date': '2027-01-11', 'start': '09:00', 'end': '09:15',
          'requestKey': 'S-1', 'recurrence': {'frequency': 'weekly', 'count': 2}}
ROOM = {'id': 'R-HARBOUR', 'buildingId': 'B-HQ', 'name': 'Harbour', 'floor': 4, 'capacity': 6}
SLOT = {'roomId': 'R-CEDAR', 'date': '2027-01-05', 'start': '10:00', 'end': '11:00'}


@pytest.mark.parametrize('not_text', [10**30, [None], {'id': 'R-CEDAR'}])
@pytest.mark.parametrize('path, body, field', [('/series', SERIES, 'roomId'), ('/waitlist', SLOT, 'roomId'), ('/rooms', ROOM, 'buildingId')])
def test_an_id_that_is_not_text_is_refused_by_name(fran, path, body, field, not_text):
    error = assert_error(fran.post(path, json={**body, field: not_text}), 400, 'VALIDATION_ERROR')
    assert field in error['message']


@pytest.mark.parametrize('day', ['9999-12-31', '0001-01-01', '1999-12-31', '2101-01-01'])
def test_a_date_far_outside_the_calendar_is_refused(ada, day):
    for response in (ada.get('/rooms/R-CEDAR/week', params={'date': day}), ada.post('/bookings', json=booking(date=day)),
                     ada.post('/series', json={**SERIES, 'date': day})):
        assert 'date' in assert_error(response, 400, 'VALIDATION_ERROR')['message']
    assert ada.get('/rooms/R-CEDAR/week', params={'date': MONDAY}).status_code == 200


@pytest.mark.parametrize('name', ['ada\n', 'dee\n', ' dee', 'dee\x00'])
def test_a_username_with_an_invisible_character_is_refused(fran, name):
    """'ada' followed by a line break would look like ada in every list (E-24)."""
    body = {'username': name, 'displayName': 'Ada Lind', 'role': 'employee', 'password': 'dee-demo-pass'}
    assert 'username' in assert_error(fran.post('/users', json=body), 400, 'VALIDATION_ERROR')['message']


HOSTILE = ['', '\x00', "' OR 1=1 --", '9' * 400, '9999-12-31', 10**30, -1, None, [None], {'a': 1}]


def test_no_operation_answers_500_to_a_malformed_value(tmp_path):
    """Every parameter and body field of every operation, one hostile value at a time, after one request that works."""
    import zap_scan
    target = zap_scan.build_target(tmp_path)
    client = TestClient(target.app, raise_server_exceptions=False)
    failed = []
    for path, operations in target.spec['paths'].items():
        for method, operation in operations.items():
            parameters = operation['parameters']
            body = operation.get('requestBody', {}).get('content', {}).get('application/json', {}).get('example')

            def send(where=None, name=None, value=None):
                values = {p['name']: p['example'] for p in parameters}
                sending = copy.deepcopy(body)
                if where == 'parameter':
                    values[name] = value
                elif where == 'field':
                    sending[name] = value
                elif where == 'body':
                    sending = value
                url = path
                for p in parameters:
                    if p['in'] == 'path':
                        url = url.replace('{%s}' % p['name'], quote(str(values.pop(p['name'])), safe=''))
                response = client.request(method, url, params={k: str(v) for k, v in values.items()}, json=sending,
                                          headers={'Authorization': f'Bearer {target.token}'})
                if response.status_code >= 500:
                    failed.append(f'{method.upper()} {path}: {where} {name} = {str(value)[:30]!r}')

            send()
            for value in HOSTILE:
                for p in parameters:
                    if value != '' or p['in'] != 'path':                # an empty path segment is another URL
                        send('parameter', p['name'], value)
                for key in body or {}:
                    send('field', key, value)
                if body is not None:
                    send('body', None, value)
    assert failed == []
    assert zap_scan.not_reached(target) == []                           # the valid requests did get in
