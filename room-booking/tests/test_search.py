"""SRCH-08: find rooms and bookings by name or title, forgiving small typing mistakes. The examples in match_cases.json are
also run on the page's own search (e2e/tests/search.spec.ts), so the two cannot drift apart."""
import json
from pathlib import Path

import pytest

from booking.matching import distance, find

from .conftest import TUESDAY, WEDNESDAY, assert_error, booking

EXAMPLES = json.loads((Path(__file__).parent / 'match_cases.json').read_text(encoding='utf-8'))


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.mark.parametrize('case', EXAMPLES['cases'], ids=lambda c: c['why'])
def test_srch08_the_shared_examples(case):
    assert find([(e, e) for e in EXAMPLES['entries']], case['text']) == (case['found'], case['similar'])


@pytest.mark.parametrize('a, b, steps', [('abc', 'abc', 0), ('abc', 'abd', 1), ('abc', 'acb', 1), ('abc', 'ab', 1), ('ab', 'abc', 1), ('', 'abc', 3), ('ca', 'abc', 3)])
def test_srch08_how_far_two_words_are_apart(a, b, steps):
    assert distance(a, b) == distance(b, a) == steps


def rooms(user, **params):
    answer = ok(user.get('/rooms', params=params))
    return [r['name'] for r in answer['rooms']], answer['similar']


def test_srch08_rooms_by_name_with_and_without_a_mistake(ada):
    assert rooms(ada, q='boreal') == (['Boreal'], False)
    assert rooms(ada, q='boreel') == (['Boreal'], True)
    assert rooms(ada, q='zzzz') == ([], False)
    assert rooms(ada, q='west lab') == (['Kiln', 'Mill'], False)          # by building too


def test_srch08_other_filters_still_apply(ada):
    assert rooms(ada, q='boreal', buildingId='B-WEST') == ([], False)
    assert rooms(ada, q='boreal', minCapacity=9) == ([], False)


def test_srch08_suggestions_stay_with_the_room_that_was_asked_for(ada):
    ok(ada.post('/bookings', json=booking()))
    window = {'date': TUESDAY, 'start': '10:00', 'end': '11:00'}
    answer = ok(ada.get('/rooms', params=window | {'q': 'boreal'}))
    assert {s['roomName'] for s in answer['suggestions']} == {'Boreal'}
    assert ok(ada.get('/rooms', params=window | {'q': 'zzzz'}))['suggestions'] == []


@pytest.mark.parametrize('path', ['/rooms', '/bookings'])
def test_srch08_a_text_that_is_too_long_is_refused(ada, path):
    ok(ada.get(path, params={'q': 'a' * 80}))
    assert_error(ada.get(path, params={'q': 'a' * 81}), 400, 'VALIDATION_ERROR')


def bookings(user, q, **params):
    answer = ok(user.get('/bookings', params={'q': q, **params}))
    return [b.get('title') for b in answer['bookings']], answer['total'], answer['similar']


@pytest.fixture
def three(ada, bo):
    ok(ada.post('/bookings', json=booking(title='Sprint planning')))
    ok(ada.post('/bookings', json=booking(title='Budget review', roomId='R-CEDAR', date=WEDNESDAY, requestKey='K2')))
    return ok(bo.post('/bookings', json=booking(title='Sprint review', roomId='R-ATLAS', requestKey='K3')))


@pytest.mark.parametrize('q, titles, similar', [
    ('planning', ['Sprint planning'], False), ('SPRINT', ['Sprint review', 'Sprint planning'], False), ('plannign', ['Sprint planning'], True),
    ('cedar', ['Budget review'], False), ('marsh', ['Sprint review'], False), ('review marsh', ['Sprint review'], False), ('payroll', [], False)])
def test_srch08_bookings_by_title_room_or_person(fran, three, q, titles, similar):
    assert bookings(fran, q) == (titles, len(titles), similar)


def test_srch08_works_with_the_other_filters_and_says_how_many_match(fran, three):
    assert bookings(fran, 'sprint', organizer='U-ADA') == (['Sprint planning'], 1, False)
    first = ok(fran.get('/bookings', params={'q': 'review', 'limit': 1}))
    assert ([b['title'] for b in first['bookings']], first['total'], first['unfilteredTotal']) == (['Sprint review'], 2, 3)
    second = ok(fran.get('/bookings', params={'q': 'review', 'limit': 1, 'cursor': first['nextCursor']}))
    assert ([b['title'] for b in second['bookings']], second['nextCursor']) == (['Budget review'], None)


@pytest.mark.parametrize('q', ['redundancies', 'redundancy', 'redundancis'])
def test_br17_search_does_not_reveal_a_private_title(ada, bo, fran, q):
    held = ok(ada.post('/bookings', json=booking(title='Redundancies', private=True)))
    assert bookings(bo, q) == ([], 0, False)          # not even that something matches
    assert [b['id'] for b in ok(bo.get('/bookings', params={'q': 'boreal'}))['bookings']] == [held['id']]          # by room it is found, without its title
    assert bookings(bo, 'boreal')[0] == [None]
    if q != 'redundancy':
        assert bookings(ada, q)[0] == bookings(fran, q)[0] == ['Redundancies']


def test_br17_an_invited_colleague_can_find_a_private_booking_by_title(ada, bo, cy):
    ok(ada.post('/bookings', json=booking(title='Surprise party', private=True, attendees=['U-BO'])))
    assert bookings(bo, 'surprise')[0] == ['Surprise party']
