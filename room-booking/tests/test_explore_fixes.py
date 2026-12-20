"""Server side of the fixes from the 2026-12-20 exploratory sessions (EXPLORATORY.md). Browser side:
e2e/tests/explore-fixes.spec.ts."""
from .conftest import assert_error, booking, set_clock


# E-04 / VIEW-13: the page needs to know whether check-in is open now, and from when.
def test_chk_window_fields(client, ada):
    created = ada.post('/bookings', json=booking(date='2027-01-04', start='10:00', end='11:00')).json()
    assert (created['checkInOpen'], created['checkInOpensAt']) == (False, '09:50')
    for when, expected in (('09:49', False), ('09:50', True), ('10:15', True), ('10:16', False)):
        set_clock(client, f'2027-01-04T{when}')
        assert ada.get(f"/bookings/{created['id']}").json()['checkInOpen'] is expected, when
    set_clock(client, '2027-01-04T09:55')
    ada.post(f"/bookings/{created['id']}/check-in")
    assert ada.get(f"/bookings/{created['id']}").json()['checkInOpen'] is False          # already checked in


def test_chk_window_is_closed_for_rooms_without_check_in(client, ada):
    created = ada.post('/bookings', json=booking(roomId='R-DUNE', attendeeCount=1, date='2027-01-04', start='10:00', end='11:00')).json()
    set_clock(client, '2027-01-04T10:00')
    assert ada.get(f"/bookings/{created['id']}").json()['checkInOpen'] is False


# E-08 / NFR-18: the page and its scripts are revalidated on every load; API answers are never stored.
def test_nfr18_static_files_are_revalidated(client, ada):
    for path in ('/', '/static/js/app.js', '/static/js/views-support.js', '/static/styles.css', '/static/i18n/en.json'):
        response = client.get(path)
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-cache', path
        assert response.headers.get('etag'), path
    assert ada.get('/me/support-requests').headers['cache-control'] == 'no-store'


# API-08 / API-10 (found while building SUP): unknown fields gave several codes and repeated the names.
def test_api08_every_unknown_field_is_the_same_code_with_fixed_text(ada, fran):
    marker = 'zq7<svg onload=1>'
    for response in (
        ada.post('/bookings', json=booking(**{marker: 1})),
        ada.post('/waitlist', json={'roomId': 'R-BOREAL', 'date': '2027-01-05', 'start': '10:00', 'end': '11:00', marker: 1}),
        fran.post('/rooms', json={'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 2, marker: 1}),
        fran.patch('/users/U-ADA', json={marker: 1}),
    ):
        error = assert_error(response, 400, 'UNKNOWN_FIELD')
        assert 'zq7' not in response.text and error.get('details') is None
    error = assert_error(ada.post('/bookings', json=booking(colour='red')), 400, 'UNKNOWN_FIELD')
    assert error['details'] == [{'field': 'colour'}] and 'colour' not in error['message']
