"""AUD-05: every audit entry has a kind of event, and the log can be filtered by it, on its own and with the other filters."""
import csv
import io
from pathlib import Path
import re

import pytest

from booking import audit

from .conftest import TUESDAY, assert_error, booking, run_job, set_clock

SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def log(user, **params):
    return ok(user.get('/audit', params={'limit': 200} | params))


def actions(user, **params):
    return {e['action'] for e in log(user, **params)['entries']}


@pytest.fixture
def a_busy_day(client, ada, bo, fran):
    """One thing of every kind that people do. The expected kinds below are the ones REQUIREMENTS.md names (AUD-05)."""
    held = ok(ada.post('/bookings', json=booking()))
    ok(bo.post('/waitlist', json=SLOT))
    ok(ada.patch(f"/bookings/{held['id']}", json={'title': 'Moved'}))
    ok(fran.patch('/rooms/R-CEDAR', json={'notes': 'New'}))
    ok(fran.post('/buildings/B-WEST/closures', json={'name': 'Stocktaking', 'date': TUESDAY}))
    ok(fran.patch('/users/U-CY', json={'displayName': 'Cy B.'}))
    ok(fran.patch('/settings', json={'horizonDays': 90}))
    ok(ada.post('/me/tokens', json={'name': 'script'}))
    ok(ada.post('/support/requests', json={'topic': 'OTHER', 'subject': 'Scarf', 'message': 'Red.', 'requestKey': 's1'}))
    client.post('/api/v1/auth/login', json={'username': 'ada', 'password': 'wrong-password'})


@pytest.mark.parametrize('category, expected', [
    ('bookings', {'BOOKING_CREATED', 'BOOKING_UPDATED'}),
    ('waitlist', {'WAITLIST_JOINED'}),
    ('rooms', {'ROOM_UPDATED', 'CLOSURE_CREATED'}),
    ('accounts', {'USER_UPDATED'}),
    ('security', {'LOGIN_FAILED', 'TOKEN_CREATED', 'TEST_SESSION'}),
    ('support', {'SUPPORT_CREATED'}),
    ('configuration', {'CONFIGURATION_CHANGED'}),
    ('system', set()),
    ('support,configuration', {'SUPPORT_CREATED', 'CONFIGURATION_CHANGED'}),
])
def test_aud05_a_kind_of_event_shows_all_of_its_kind_and_nothing_else(a_busy_day, aud, category, expected):
    result = log(aud, category=category)
    assert {e['action'] for e in result['entries']} == expected
    assert {e['category'] for e in result['entries']} <= set(category.split(','))
    everything = log(aud)
    assert result['total'] == sum(e['action'] in expected for e in everything['entries'])
    assert result['unfilteredTotal'] == everything['total']                                             # VIEW-16


def test_aud05_what_the_system_does_by_itself_is_found_as_such(client, ada, aud):
    ok(ada.post('/bookings', json=booking()))
    set_clock(client, '2028-06-01T08:00')
    assert run_job(client, 'anonymize-old-data') != []
    [entry] = log(aud, category='system')['entries']
    assert (entry['action'], entry['actor'], entry['category']) == ('DATA_ANONYMIZED', 'system', 'system')


def test_aud05_aud03_it_narrows_together_with_the_other_filters(a_busy_day, aud):
    assert actions(aud, category='bookings', actor='U-ADA') == {'BOOKING_CREATED', 'BOOKING_UPDATED'}
    assert actions(aud, category='bookings', actor='U-BO') == set()
    assert actions(aud, category='bookings', action='BOOKING_UPDATED') == {'BOOKING_UPDATED'}
    assert actions(aud, category='bookings', action='ROOM_UPDATED') == set()
    assert actions(aud, category='rooms', entity='closure') == {'CLOSURE_CREATED'}
    assert actions(aud, category='rooms', **{'from': TUESDAY}) == set()


@pytest.mark.parametrize('category', ['party', 'bookings,party', 'BOOKINGS', ','])
def test_aud05_an_unknown_kind_is_refused_and_the_known_ones_named(aud, category):
    error = assert_error(aud.get('/audit', params={'category': category}), 400, 'VALIDATION_ERROR')
    assert error['details'][0]['field'] == 'category'
    assert 'bookings, waitlist, rooms, accounts, security, support, configuration, system' in error['message']


def test_aud05_the_csv_names_the_kind_and_follows_the_filter(a_busy_day, fran):
    rows = list(csv.DictReader(io.StringIO(fran.get('/audit', params={'category': 'rooms', 'format': 'csv'}).text)))
    assert [(r['category'], r['action']) for r in rows] == [('rooms', 'ROOM_UPDATED'), ('rooms', 'CLOSURE_CREATED')]


def test_aud05_the_history_of_a_booking_names_the_kind_too(ada):
    held = ok(ada.post('/bookings', json=booking()))
    assert [e['category'] for e in ok(ada.get(f"/bookings/{held['id']}/history"))['entries']] == ['bookings']


def test_aud05_the_list_of_kinds_covers_every_action_the_app_writes_once(aud):
    listed = [a for c in ok(aud.get('/audit/event-types'))['categories'] for a in c['actions']]
    assert len(listed) == len(set(listed))
    code = ''.join(p.read_text(encoding='utf-8') for p in Path(audit.__file__).parent.glob('*.py') if p.name not in ('audit.py', 'contract.py'))
    never = [a for a in listed if not re.search(rf"'{a}'", code)]
    assert never == [], 'offered as a filter, but nothing in the app writes it'


def test_aud05_an_action_without_a_kind_cannot_be_written(settings):
    with pytest.raises(LookupError, match='BOOKING_TELEPORTED has no category'):
        audit.record(None, settings, 'system', 'BOOKING_TELEPORTED', 'booking', 'BK-1')
