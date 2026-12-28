"""CAL-05: what a private calendar link shows, and above all what it must not show. The link works without signing in, so
whoever holds it reads everything in it. Written after a random sample (seed 3, 2026-12-28) showed that a link listing
everybody's bookings would have passed every test."""
import re

import pytest

from .conftest import TUESDAY, WEDNESDAY, booking, set_clock


def made(user, title, **overrides):
    answer = user.post('/bookings', json=booking(title=title, requestKey=title, **overrides))
    assert answer.status_code == 201, answer.text
    return answer.json()


def link(user):
    return user.get('/me/calendar-feed').json()['feedUrl']


def titles(client, url):
    """What a calendar program sees: it only has the address, no session and no key."""
    answer = client.get(url)
    assert answer.status_code == 200 and answer.headers['content-type'].startswith('text/calendar')
    return re.findall(r'^SUMMARY:(.*)\r$', answer.text, re.M)


def test_cal05_the_link_holds_the_persons_own_bookings_and_invitations_and_nobody_elses(client, ada, bo, cy, fran):
    made(ada, 'Mine')
    made(bo, 'I am invited', roomId='R-CEDAR', attendees=['U-ADA'])
    made(bo, 'Only Bo', roomId='R-CEDAR', start='11:00', end='12:00')
    made(fran, 'Only Fran', roomId='R-EMBER', date=WEDNESDAY)
    assert sorted(titles(client, link(ada))) == ['I am invited', 'Mine']
    assert sorted(titles(client, link(bo))) == ['I am invited', 'Only Bo']
    assert titles(client, link(cy)) == []


@pytest.mark.parametrize('who', ['fran', 'aud', 'cy'])
def test_cal05_reading_everything_or_acting_for_somebody_does_not_widen_the_link(client, ada, as_user, who):
    """An admin and an auditor may read all bookings in the app and Cy books for Ada, but a link is about its owner only."""
    made(ada, 'Salary talk', private=True)
    made(ada, 'Planning', roomId='R-CEDAR')
    assert titles(client, link(as_user(who))) == []


def test_cal05_br17_a_private_booking_is_named_in_the_link_of_those_who_may_read_it_only(client, ada, bo, cy):
    made(ada, 'Salary talk', private=True, attendees=['U-BO'])
    assert titles(client, link(ada)) == titles(client, link(bo)) == ['Salary talk']
    assert 'Salary talk' not in client.get(link(cy)).text


def test_cal05_what_was_called_off_leaves_the_calendar_and_the_rest_stays(client, ada):
    off = made(ada, 'Called off')
    made(ada, 'Still on', roomId='R-CEDAR')
    assert ada.post(f"/bookings/{off['id']}/cancel", json={}).status_code == 200
    assert titles(client, link(ada)) == ['Still on']


def test_cal05_a_past_meeting_stays_for_30_days(client, ada):
    made(ada, 'Tuesday')                                    # 5 January
    url = link(ada)
    for now, shown in (('2027-01-06T08:00', ['Tuesday']), ('2027-02-04T12:00', ['Tuesday']), ('2027-02-05T12:00', [])):
        set_clock(client, now)
        assert titles(client, url) == shown, now


def test_cal05_each_entry_has_the_right_time_room_and_state(client, ada):
    held = made(ada, 'Planning; part 1, budget')
    text = client.get(link(ada)).text
    day = TUESDAY.replace('-', '')
    for expected in (f"UID:{held['id']}@room-booking.demo", f'DTSTART;TZID=Europe/Berlin:{day}T100000', f'DTEND;TZID=Europe/Berlin:{day}T110000',
                     'LOCATION:Boreal', 'STATUS:CONFIRMED', r'SUMMARY:Planning\; part 1\, budget'):
        assert expected in text.split('\r\n'), expected
