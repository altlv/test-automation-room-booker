"""NFR-11: every UI text comes from resource files, and English and German cover the same keys."""
import json
from pathlib import Path
import re

from booking.audit import CATEGORIES, CATEGORY
from booking.notifications import TYPES
from booking.rooms import ACCESSIBILITY, EQUIPMENT, ROLES

STATIC = Path(__file__).resolve().parent.parent / 'static'
EN = json.loads((STATIC / 'i18n' / 'en.json').read_text(encoding='utf-8'))
DE = json.loads((STATIC / 'i18n' / 'de.json').read_text(encoding='utf-8'))


def used_keys():
    keys = set()
    for path in [*(STATIC / 'js').glob('*.js'), STATIC / 'index.html']:
        text = path.read_text(encoding='utf-8')
        keys |= set(re.findall(r"\bt\('([\w.\-]+)'", text))
        keys |= {k for pair in re.findall(r"t\([^()]*\? '([\w.\-]+)' : '([\w.\-]+)'", text) for k in pair}
        keys |= set(re.findall(r'data-i18n="([^"]+)"', text))
        keys |= set(re.findall(r"label: '([\w.]+)'", text))
        keys |= set(re.findall(r"'(reports\.[\w]+)'", text))
    families = {'status': ['pending', 'active', 'checked_in', 'cancelled', 'released', 'rejected', 'waiting', 'offered', 'claimed', 'expired', 'left'],
                'eq': EQUIPMENT, 'acc': ACCESSIBILITY, 'role': ROLES, 'notif': TYPES,
                'reason': ['booked', 'past', 'closed-day', 'outside-opening-hours', 'closure', 'inactive', 'outside-dates', 'not-bookable', 'too-long', 'maintenance'],
                'reasonCode': ['NO_SHOW', 'ROOM_DEACTIVATED', 'ROOM_DATES_CHANGED', 'HOURS_CHANGED', 'CLOSURE', 'USER_DEACTIVATED', 'APPROVAL_REJECTED', 'MAINTENANCE'],
                'bookings': ['upcoming', 'past', 'all'], 'admin': ['rooms', 'closures', 'users'],
                'auditCategory': CATEGORIES, 'action': CATEGORY,
                'reports': ['utilization', 'no-shows', 'right-sizing']}
    keys |= {f'{family}.{value}' for family, values in families.items() for value in values}
    return keys


def test_nfr11_every_used_key_has_an_english_text():
    missing = sorted(used_keys() - set(EN))
    assert missing == []


def test_nfr11_german_covers_every_english_key_and_placeholder():
    assert set(DE) == set(EN)
    for key, text in EN.items():
        assert set(re.findall(r'\{(\w+)\}', text)) == set(re.findall(r'\{(\w+)\}', DE[key])), key


def test_ui_is_served_with_modules(anon):
    page = anon.get('/').text
    assert '<script type="module" src="/static/js/app.js">' in page and '<script>' not in page   # no inline script (CSP)
    for name in ('app', 'core', 'booking-dialog', 'views-rooms', 'views-bookings', 'views-admin', 'views-other'):
        assert anon.get(f'/static/js/{name}.js').status_code == 200
    assert anon.get('/static/i18n/de.json').json()['appName'] == 'Raumbuchung'


def test_agent01_webmcp_registers_the_documented_tools_and_unregisters_by_signal():
    """A static check: the browser-level behaviour (AGENT-01..05) is checked by hand, see REQUIREMENTS.md."""
    source = (STATIC / 'js' / 'webmcp.js').read_text(encoding='utf-8')
    names = set(re.findall(r"name: '([a-z_]+)'", source))
    assert names == {'search_rooms', 'list_my_bookings', 'book_room', 'cancel_booking', 'open_floor_view', 'show_removed_bookings'}
    assert 'registerTool(definition, { signal: controller.signal })' in source
    assert 'navigator.modelContext || document.modelContext' in source
    assert 'requestUserInteraction' in source, 'cancel_booking must ask a person first'
    app = (STATIC / 'js' / 'app.js').read_text(encoding='utf-8')
    assert 'registerTools();' in app and 'unregisterTools();' in app
