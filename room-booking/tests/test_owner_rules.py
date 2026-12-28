"""The product owner's decisions of 2026-12-27: ROOM-01, ROOM-07, ROOM-09, BR-24, BR-25, CHK-03, AUD-01, VIEW-16.

Every expected value comes from the wording in REQUIREMENTS.md, not from what the app happens to answer. Each test checks
the outcome a person cares about: what is stored afterwards, and what is not possible."""
import csv
import io

import pytest

from .conftest import MONDAY, SATURDAY, TUESDAY, assert_error, booking, outbox, run_job, set_clock

HQ = '/buildings/B-HQ/floors'


def book(user, **values):
    response = user.post('/bookings', json=booking(**values))
    assert response.status_code == 201, response.text
    return response.json()


def floors(user, **params):
    return {(f['buildingId'], f['id']): f for f in user.get('/floors', params=params).json()['floors']}


def free_times(user, room='R-BOREAL', date=TUESDAY):
    return [(f['start'], f['end']) for f in user.get(f'/rooms/{room}/schedule', params={'date': date}).json()['free']]


# ---------- ROOM-09 floors ----------
def test_room09_a_new_floor_can_hold_a_room_and_shows_its_name(ada, fran):
    made = fran.post(HQ, json={'id': 5, 'name': '  Library '})
    assert made.status_code == 201 and (made.json()['id'], made.json()['name'], made.json()['roomCount']) == (5, 'Library', 0)
    fran.post('/rooms', json={'id': 'R-QUIET', 'buildingId': 'B-HQ', 'name': 'Quiet', 'floor': 5, 'capacity': 3})
    room = ada.get('/rooms/R-QUIET').json()
    assert (room['floor'], room['floorName']) == (5, 'Library')
    assert floors(ada)['B-HQ', 5]['roomCount'] == 1


def test_room09_renaming_a_floor_shows_on_its_rooms(ada, fran):
    assert fran.patch(f'{HQ}/1', json={'name': 'Harbour side'}).status_code == 200
    assert ada.get('/rooms/R-ATLAS').json()['floorName'] == 'Harbour side'


def test_room09_a_floor_with_rooms_cannot_be_removed_and_the_refusal_names_them(fran):
    fran.post('/rooms/R-EMBER/deactivate')                                             # out of service still counts
    error = assert_error(fran.patch(f'{HQ}/3', json={'active': False}), 409, 'FLOOR_IN_USE')
    assert 'Ember' in error['message'] and error['details'] == [{'roomId': 'R-EMBER', 'roomName': 'Ember'}]
    assert floors(fran)['B-HQ', 3]['active'] is True


def test_room09_a_removed_floor_is_hidden_unusable_and_can_be_restored(ada, fran):
    fran.patch('/rooms/R-EMBER', json={'floor': 1})
    assert fran.patch(f'{HQ}/3', json={'active': False}).status_code == 200
    assert ('B-HQ', 3) not in floors(fran)
    assert floors(fran, includeRemoved=True)['B-HQ', 3]['active'] is False
    assert_error(fran.patch('/rooms/R-EMBER', json={'floor': 3}), 422, 'UNKNOWN_FLOOR')
    assert ada.get('/rooms/R-EMBER').json()['floor'] == 1
    assert_error(fran.post(HQ, json={'id': 3, 'name': 'Again'}), 409, 'FLOOR_EXISTS')    # restore it instead
    fran.patch(f'{HQ}/3', json={'active': True})
    assert fran.patch('/rooms/R-EMBER', json={'floor': 3}).status_code == 200


def test_room09_the_same_number_in_another_building_is_another_floor(fran):
    assert fran.post('/buildings/B-WEST/floors', json={'id': 4, 'name': 'Attic'}).status_code == 201
    names = {k: f['name'] for k, f in floors(fran).items() if k[1] == 4}
    assert names == {('B-HQ', 4): 'Roof terrace', ('B-NORTH', 4): 'Boardroom', ('B-WEST', 4): 'Attic'}
    assert set(floors(fran, buildingId='B-WEST')) == {('B-WEST', 0), ('B-WEST', 1), ('B-WEST', 4)}


@pytest.mark.parametrize('body', [{'id': '5', 'name': 'X'}, {'id': 5.5, 'name': 'X'}, {'id': True, 'name': 'X'}, {'name': 'X'},
                                  {'id': 101, 'name': 'X'}, {'id': -6, 'name': 'X'}, {'id': 5}, {'id': 5, 'name': ' '}, {'id': 5, 'name': 'x' * 41}])
def test_room09_a_floor_needs_a_whole_number_and_a_name(fran, body):
    before = floors(fran, includeRemoved=True)
    assert_error(fran.post(HQ, json=body), 400, 'VALIDATION_ERROR')
    assert floors(fran, includeRemoved=True) == before


@pytest.mark.parametrize('number', [-5, 100])
def test_room09_the_lowest_and_highest_floor(fran, number):
    assert fran.post(HQ, json={'id': number, 'name': 'x' * 40}).status_code == 201


@pytest.mark.parametrize('body', [{}, {'active': 'no'}, {'name': ''}])
def test_room09_a_bad_change_to_a_floor_changes_nothing(fran, body):
    assert_error(fran.patch(f'{HQ}/4', json=body), 400, 'VALIDATION_ERROR')
    assert (floors(fran)['B-HQ', 4]['name'], floors(fran)['B-HQ', 4]['active']) == ('Roof terrace', True)


def test_room09_unknown_floors_buildings_and_fields(fran):
    assert_error(fran.patch(f'{HQ}/77', json={'name': 'X'}), 404, 'FLOOR_NOT_FOUND')
    assert_error(fran.patch(f'{HQ}/{10 ** 20}', json={'name': 'X'}), 404, 'FLOOR_NOT_FOUND')     # more than the database can hold
    assert_error(fran.post('/buildings/B-NOPE/floors', json={'id': 1, 'name': 'X'}), 404, 'BUILDING_NOT_FOUND')
    assert_error(fran.get('/floors', params={'buildingId': 'B-NOPE'}), 404, 'BUILDING_NOT_FOUND')
    assert_error(fran.post(HQ, json={'id': 5, 'name': 'X', 'colour': 'red'}), 400, 'UNKNOWN_FIELD')
    assert_error(fran.patch(f'{HQ}/4', json={'id': 5}), 400, 'UNKNOWN_FIELD')               # the number is the ID


@pytest.mark.parametrize('who', ['ada', 'cy', 'aud'])
def test_room09_only_admins_change_floors_and_only_admins_and_auditors_see_removed_ones(as_user, who):
    user = as_user(who)
    assert_error(user.post(HQ, json={'id': 5, 'name': 'Mine'}), 403, 'FORBIDDEN')
    assert_error(user.patch(f'{HQ}/4', json={'active': False}), 403, 'FORBIDDEN')
    assert ('B-HQ', 4) in floors(user) and ('B-HQ', 5) not in floors(user)
    assert user.get('/floors', params={'includeRemoved': True}).status_code == (200 if who == 'aud' else 403)


# ---------- ROOM-01 size and notes ----------
def test_room01_a_room_has_size_and_notes_that_everyone_can_read(ada, fran):
    made = fran.post('/rooms', json={'id': 'R-NEW', 'buildingId': 'B-HQ', 'name': 'New', 'floor': 4, 'capacity': 6, 'sizeM2': 21, 'notes': ' Ring the bell. '})
    assert made.status_code == 201
    seen = ada.get('/rooms/R-NEW').json()
    assert (seen['sizeM2'], seen['notes'], seen['floorName']) == (21, 'Ring the bell.', 'Roof terrace')
    fran.patch('/rooms/R-NEW', json={'notes': 'Bell is broken.'})
    seen = ada.get('/rooms/R-NEW').json()
    assert (seen['sizeM2'], seen['notes'], seen['capacity']) == (21, 'Bell is broken.', 6)          # only the notes changed
    fran.patch('/rooms/R-NEW', json={'sizeM2': None, 'notes': ''})
    seen = ada.get('/rooms/R-NEW').json()
    assert (seen['sizeM2'], seen['notes']) == (None, '')                                  # both optional


@pytest.mark.parametrize('change', [{'sizeM2': 0}, {'sizeM2': 5001}, {'sizeM2': 12.5}, {'sizeM2': '12'}, {'sizeM2': True}, {'notes': 'x' * 501}, {'notes': None}])
def test_room01_bad_size_or_notes_change_nothing(fran, change):
    before = fran.get('/rooms/R-CEDAR').json()
    assert_error(fran.patch('/rooms/R-CEDAR', json=change), 400, 'VALIDATION_ERROR')
    assert fran.get('/rooms/R-CEDAR').json() == before


def test_room01_a_room_needs_an_existing_floor_of_its_own_building(fran):
    body = {'id': 'R-NEW', 'buildingId': 'B-WEST', 'name': 'New', 'floor': 3, 'capacity': 6}      # HQ has a floor 3, West Lab does not
    assert_error(fran.post('/rooms', json=body), 422, 'UNKNOWN_FLOOR')
    assert_error(fran.get('/rooms/R-NEW'), 404, 'ROOM_NOT_FOUND')


# ---------- ROOM-07 07:00-21:30, up to the whole day ----------
@pytest.mark.parametrize('room', ['R-BOREAL', 'R-FJORD', 'R-MILL'])                      # one per building
def test_room07_a_room_can_be_booked_for_the_whole_day(ada, room):
    made = book(ada, roomId=room, start='07:00', end='21:30')
    assert (made['start'], made['end'], made['status']) == ('07:00', '21:30', 'active')
    assert free_times(ada, room) == []


@pytest.mark.parametrize('end', ['10:15', '10:30', '10:45', '11:00'])
def test_room07_lengths_go_up_in_quarter_hours(ada, end):
    assert book(ada, start='10:00', end=end)['end'] == end


@pytest.mark.parametrize('start, end, status, code', [
    ('06:45', '08:00', 422, 'OUTSIDE_OPENING_HOURS'), ('21:15', '21:45', 422, 'OUTSIDE_OPENING_HOURS'),
    ('10:00', '10:20', 400, 'VALIDATION_ERROR'), ('10:05', '10:20', 400, 'VALIDATION_ERROR')])
def test_room07_not_before_7_not_after_21_30_and_not_between_quarters(ada, start, end, status, code):
    assert_error(ada.post('/bookings', json=booking(start=start, end=end)), status, code)
    assert free_times(ada) == [('07:00', '21:30')]


def test_room07_find_a_time_offers_a_whole_day(ada):
    slots = ada.get('/find-time', params={'from': TUESDAY, 'to': TUESDAY, 'duration': 870, 'roomIds': 'R-BOREAL'}).json()['slots']
    assert [(s['start'], s['end']) for s in slots] == [('07:00', '21:30')]


# ---------- BR-24 the original booker ----------
def end_delegation(fran):
    assert fran.patch('/users/U-ADA', json={'delegates': []}).status_code == 200


def test_br24_every_booking_names_who_booked_it_and_that_never_changes(ada, bo, cy, fran):
    made = book(cy, organizerId='U-ADA', private=True)
    ada.patch(f"/bookings/{made['id']}", json={'title': 'Renamed by the organizer'})
    seen = bo.get(f"/bookings/{made['id']}").json()                                        # also on someone else's private booking
    assert (seen['createdBy'], seen['createdByName'], seen['organizerAlias']) == ('U-CY', 'Cy Okafor', 'Ada Lindqvist')
    assert 'title' not in seen
    listed = [b for b in fran.get('/bookings').json()['bookings'] if b['id'] == made['id']]
    assert [b['createdByName'] for b in listed] == ['Cy Okafor']


def test_br24_the_original_booker_can_cancel_without_acting_for_the_organizer(ada, cy, fran):
    made = book(cy, organizerId='U-ADA')
    end_delegation(fran)
    assert made['id'] in [b['id'] for b in cy.get('/bookings', params={'mine': True}).json()['bookings']]
    assert_error(cy.patch(f"/bookings/{made['id']}", json={'start': '12:00', 'end': '13:00'}), 403, 'FORBIDDEN')   # changing is not included
    assert cy.post(f"/bookings/{made['id']}/cancel").status_code == 200
    assert ada.get(f"/bookings/{made['id']}").json()['status'] == 'cancelled'
    assert free_times(ada) == [('07:00', '21:30')]


def test_br24_the_original_booker_can_end_it_sooner_without_acting_for_the_organizer(client, ada, bo, cy, fran):
    made = book(cy, organizerId='U-ADA', date=MONDAY, start='10:00', end='12:00')
    end_delegation(fran)
    set_clock(client, '2027-01-04T10:40')
    assert_error(bo.post(f"/bookings/{made['id']}/end"), 403, 'FORBIDDEN')                      # bo has nothing to do with it
    assert ada.get(f"/bookings/{made['id']}").json()['end'] == '12:00'
    assert cy.post(f"/bookings/{made['id']}/end").status_code == 200
    seen = ada.get(f"/bookings/{made['id']}").json()
    assert (seen['end'], seen['originalEnd']) == ('10:45', '12:00')
    assert ('10:45', '21:30') in free_times(ada, date=MONDAY)


# ---------- CHK-03 ending sooner ----------
def test_chk03_a_booking_that_has_not_started_is_cancelled_not_ended(client, ada):
    made = book(ada, date=MONDAY)
    set_clock(client, '2027-01-04T09:59')
    assert_error(ada.post(f"/bookings/{made['id']}/end"), 409, 'BOOKING_NOT_STARTED')
    assert ada.get(f"/bookings/{made['id']}").json()['end'] == '11:00'
    set_clock(client, '2027-01-04T10:00')
    assert ada.post(f"/bookings/{made['id']}/end").json()['end'] == '10:15'


def test_chk03_ending_without_check_in_is_not_reported_as_a_no_show(client, ada, fran):
    made = book(ada, date=MONDAY)
    set_clock(client, '2027-01-04T10:05')
    ada.post(f"/bookings/{made['id']}/end")
    set_clock(client, '2027-01-04T10:30')
    assert run_job(client, 'release-no-shows') == []
    assert ada.get(f"/bookings/{made['id']}").json()['status'] == 'checked_in'


def test_chk03_a_room_without_check_in_can_also_be_freed_sooner(client, ada):
    made = book(ada, roomId='R-DUNE', attendeeCount=1, date=MONDAY, start='10:00', end='12:00')
    set_clock(client, '2027-01-04T10:20')
    ended = ada.post(f"/bookings/{made['id']}/end").json()
    assert (ended['end'], ended['status'], ended['checkedInAt']) == ('10:30', 'active', None)


def test_chk03_a_cancelled_booking_cannot_be_ended(client, ada):
    made = book(ada, date=MONDAY)
    ada.post(f"/bookings/{made['id']}/cancel")
    set_clock(client, '2027-01-04T10:05')
    assert_error(ada.post(f"/bookings/{made['id']}/end"), 409, 'INVALID_STATUS_TRANSITION')


# ---------- BR-25 waitlist management ----------
SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


@pytest.fixture
def waiting(ada, bo, cy):
    """Cy has the room 10:00-11:00 and 14:00-15:00 on Tuesday; Bo waits for the first of them."""
    taken = book(cy, requestKey='taken')
    later = book(cy, requestKey='later', start='14:00', end='15:00')
    entry = bo.post('/waitlist', json=SLOT)
    assert entry.status_code == 201
    return {'booking': taken['id'], 'later': later['id'], 'entry': entry.json()}


def test_br25_an_entry_states_room_date_time_and_contact_person(fran, waiting):
    [seen] = fran.get('/waitlist').json()['entries']
    assert {k: seen[k] for k in ('roomName', 'date', 'start', 'end', 'userId', 'contactName', 'status')} == {
        'roomName': 'Boreal', 'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'userId': 'U-BO', 'contactName': 'Bo Marsh', 'status': 'waiting'}


def test_br25_an_admin_adds_someone_who_then_gets_the_offer(client, ada, cy, fran, waiting):
    made = fran.post('/waitlist', json=SLOT | {'start': '14:00', 'end': '15:00', 'userId': 'U-ADA'})
    assert made.status_code == 201 and made.json()['contactName'] == 'Ada Lindqvist'
    assert 'Fran Duval put you on the waitlist for Boreal' in outbox(client, recipient='ada', type='WAITLIST_CHANGED')[0]['body']
    cy.post(f"/bookings/{waiting['later']}/cancel")
    assert [(e['id'], e['status']) for e in ada.get('/me/waitlist').json()['entries']] == [(made.json()['id'], 'offered')]


def test_br25_changing_the_contact_person_moves_the_offer_to_them(client, cy, fran, waiting):
    changed = fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'userId': 'U-ADA'})
    assert changed.status_code == 200 and changed.json()['position'] == waiting['entry']['position']      # keeps the place in line
    assert 'changed your waitlist entry' in outbox(client, recipient='ada', type='WAITLIST_CHANGED')[0]['body']
    assert 'took you off the waitlist' in outbox(client, recipient='bo', type='WAITLIST_CHANGED')[0]['body']
    cy.post(f"/bookings/{waiting['booking']}/cancel")
    assert len(outbox(client, recipient='ada', type='WAITLIST_OFFER')) == 1
    assert outbox(client, recipient='bo', type='WAITLIST_OFFER') == []


def test_br25_changing_the_time_changes_what_is_waited_for(client, bo, cy, fran, waiting):
    assert fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'start': '14:00', 'end': '15:00'}).status_code == 200
    cy.post(f"/bookings/{waiting['booking']}/cancel")
    assert outbox(client, recipient='bo', type='WAITLIST_OFFER') == []
    cy.post(f"/bookings/{waiting['later']}/cancel")
    [offer] = outbox(client, recipient='bo', type='WAITLIST_OFFER')
    assert '14:00-15:00' in offer['body']


def test_br25_an_admin_removes_an_entry_and_the_person_is_told(client, bo, cy, fran, waiting):
    assert fran.delete(f"/waitlist/{waiting['entry']['id']}").json()['status'] == 'left'
    [told] = outbox(client, recipient='bo', type='WAITLIST_CHANGED')
    assert f'Boreal on {TUESDAY} 10:00-11:00' in told['body']
    cy.post(f"/bookings/{waiting['booking']}/cancel")
    assert outbox(client, recipient='bo', type='WAITLIST_OFFER') == []


def test_br25_nobody_is_told_what_they_did_themselves(client, bo, waiting):
    bo.delete(f"/waitlist/{waiting['entry']['id']}")
    assert outbox(client, type='WAITLIST_CHANGED') == []


@pytest.mark.parametrize('change, status, code', [
    ({'start': '16:00', 'end': '17:00'}, 409, 'SLOT_AVAILABLE'), ({'date': SATURDAY}, 422, 'SLOT_NOT_BOOKABLE'),
    ({'start': '11:00', 'end': '10:00'}, 400, 'VALIDATION_ERROR'), ({'start': '10:10'}, 400, 'VALIDATION_ERROR'),
    ({'userId': 'U-NOPE'}, 422, 'UNKNOWN_USER'), ({'userId': 'U-AUD'}, 422, 'UNKNOWN_USER'), ({'userId': 7}, 400, 'VALIDATION_ERROR'),
    ({}, 400, 'VALIDATION_ERROR'), ({'status': 'offered'}, 400, 'UNKNOWN_FIELD')])
def test_br25_a_change_that_makes_no_sense_changes_nothing(fran, waiting, change, status, code):
    assert_error(fran.patch(f"/waitlist/{waiting['entry']['id']}", json=change), status, code)
    assert fran.get('/waitlist').json()['entries'] == [waiting['entry']]


def test_br25_only_a_waiting_entry_can_be_changed_and_no_duplicates(cy, fran, waiting):
    fran.post('/waitlist', json=SLOT | {'userId': 'U-ADA'})
    assert_error(fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'userId': 'U-ADA'}), 409, 'ALREADY_WAITING')
    cy.post(f"/bookings/{waiting['booking']}/cancel")                                                     # now offered to Bo
    assert_error(fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'userId': 'U-FRAN'}), 409, 'WAITLIST_ENTRY_NOT_WAITING')


def test_br25_who_may_see_and_manage_the_whole_waitlist(ada, cy, aud, waiting):
    entry = waiting['entry']['id']
    for user in (ada, cy, aud):
        assert_error(user.patch(f'/waitlist/{entry}', json={'userId': 'U-ADA'}), 403, 'FORBIDDEN')
        assert_error(user.delete(f'/waitlist/{entry}'), 403, 'FORBIDDEN')
    assert_error(ada.get('/waitlist'), 403, 'FORBIDDEN')
    assert_error(ada.post('/waitlist', json=SLOT | {'userId': 'U-CY'}), 403, 'FORBIDDEN')        # only for people one may book for
    assert cy.post('/waitlist', json=SLOT | {'userId': 'U-ADA'}).status_code == 201             # an assistant may, for a delegator
    assert [e['userId'] for e in aud.get('/waitlist').json()['entries']] == ['U-BO', 'U-ADA']


# ---------- VIEW-16 counts ----------
def test_view16_the_waitlist_counts_follow_the_filter(cy, fran, waiting):
    fran.post('/waitlist', json=SLOT | {'userId': 'U-ADA'})
    fran.delete(f"/waitlist/{waiting['entry']['id']}")
    for params, matching in (({}, 2), ({'status': 'waiting,offered'}, 1), ({'contact': 'U-BO'}, 1), ({'buildingId': 'B-WEST'}, 0), ({'limit': 1}, 2)):
        page = fran.get('/waitlist', params=params).json()
        assert (page['total'], page['unfilteredTotal']) == (matching, 2), params
    assert_error(fran.get('/waitlist', params={'status': 'gone'}), 400, 'VALIDATION_ERROR')


def test_view16_booking_counts_follow_the_filter(ada, bo, fran):
    book(ada, requestKey='a')
    gone = book(ada, requestKey='b', start='12:00', end='13:00')
    ada.post(f"/bookings/{gone['id']}/cancel")
    book(bo, requestKey='c', roomId='R-CEDAR')
    live = fran.get('/bookings', params={'status': 'pending,active,checked_in', 'limit': 1}).json()
    assert (len(live['bookings']), live['total'], live['unfilteredTotal']) == (1, 2, 3)
    mine = ada.get('/bookings', params={'mine': True, 'status': 'active'}).json()
    assert (mine['total'], mine['unfilteredTotal']) == (1, 2)                                        # of Ada's own


def test_view16_support_and_audit_counts_follow_the_filter(ada, fran):
    first = ada.post('/support/requests', json={'topic': 'OTHER', 'subject': 'One', 'message': 'x', 'requestKey': '1'}).json()
    ada.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Two', 'message': 'x', 'requestKey': '2'})
    fran.post(f"/support/requests/{first['id']}/close", json={})
    inbox = fran.get('/support/inbox').json()
    assert (inbox['total'], inbox['hiddenClosed'], inbox['unfilteredTotal']) == (1, 1, 2)
    everything = fran.get('/audit').json()
    support = fran.get('/audit', params={'actor': 'U-FRAN'}).json()
    assert everything['total'] == everything['unfilteredTotal'] == support['unfilteredTotal'] > support['total'] > 0


# ---------- AUD-01 traceable entries ----------
def test_aud01_an_issued_key_says_who_when_and_what(client, ada, fran):
    made = ada.post('/me/tokens', json={'name': 'nightly script'}, headers={'X-Request-Id': 'trace-42'}).json()
    ada.delete(f"/me/tokens/{made['id']}")
    issued, revoked = fran.get('/audit', params={'entity': 'api_token', 'entityId': made['id']}).json()['entries']
    assert (issued['action'], issued['actor'], issued['actorName'], issued['at'], issued['requestId']) == (
        'TOKEN_CREATED', 'U-ADA', 'Ada Lindqvist', '2027-01-04T07:00:00+00:00', 'trace-42')
    assert issued['after'] == {'tokenId': made['id'], 'name': 'nightly script', 'ownerId': 'U-ADA', 'ownerName': 'Ada Lindqvist', 'role': 'employee',
                               'createdAt': '2027-01-04T07:00:00+00:00', 'lastUsedAt': None, 'revokedAt': None}
    assert (revoked['action'], revoked['before']['revokedAt'], revoked['after']['revokedAt']) == ('TOKEN_REVOKED', None, '2027-01-04T07:00:00+00:00')
    assert made['token'] not in fran.get('/audit', params={'format': 'csv'}).text


def test_aud01_an_entry_says_how_the_person_was_signed_in(client, ada, fran):
    key = ada.post('/me/tokens', json={'name': 'script'}).json()
    script = {'Authorization': f"Bearer {key['token']}"}
    made = client.post('/api/v1/bookings', json=booking(), headers=script).json()
    signed_in = client.post('/api/v1/test/session', json={'username': 'ada'}).json()
    client.post(f"/api/v1/bookings/{made['id']}/cancel", headers={'X-CSRF-Token': signed_in['csrfToken']})
    client.cookies.clear()
    entries = fran.get('/audit', params={'entity': 'booking'}).json()['entries']
    assert [(e['action'], e['via']) for e in entries] == [('BOOKING_CREATED', key['id']), ('BOOKING_CANCELLED', 'session')]


def test_aud01_what_the_system_does_is_marked_as_the_system(client, ada, fran):
    book(ada, date=MONDAY)
    set_clock(client, '2027-01-04T10:15')
    run_job(client, 'release-no-shows')
    [entry] = fran.get('/audit', params={'action': 'BOOKING_RELEASED'}).json()['entries']
    assert (entry['actor'], entry['actorName'], entry['via']) == ('system', None, 'system')


def test_aud01_floors_rooms_and_waitlist_changes_keep_the_values_before_and_after(fran, waiting):
    fran.patch(f'{HQ}/4', json={'name': 'Terrace'})
    fran.patch(f'{HQ}/4', json={'active': False})
    fran.patch(f'{HQ}/4', json={'active': True})
    fran.patch('/rooms/R-CEDAR', json={'notes': 'New chairs.'})
    fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'userId': 'U-ADA'})
    seen = {e['action']: e for e in fran.get('/audit', params={'actor': 'U-FRAN'}).json()['entries']}
    assert (seen['FLOOR_UPDATED']['entityId'], seen['FLOOR_UPDATED']['before']['name'], seen['FLOOR_UPDATED']['after']['name']) == ('B-HQ/4', 'Roof terrace', 'Terrace')
    assert (seen['FLOOR_REMOVED']['after']['active'], seen['FLOOR_RESTORED']['after']['active']) == (False, True)
    assert (seen['ROOM_UPDATED']['before']['notes'], seen['ROOM_UPDATED']['after']['notes']) == ('Tables can be moved; please put them back.', 'New chairs.')
    assert (seen['WAITLIST_UPDATED']['before']['contactName'], seen['WAITLIST_UPDATED']['after']['contactName']) == ('Bo Marsh', 'Ada Lindqvist')


def test_aud01_a_change_that_changes_nothing_leaves_no_entry(fran, waiting):
    fran.patch(f'{HQ}/4', json={'name': 'Roof terrace'})
    fran.patch(f"/waitlist/{waiting['entry']['id']}", json={'userId': 'U-BO'})
    assert {e['action'] for e in fran.get('/audit', params={'actor': 'U-FRAN'}).json()['entries']} <= {'TEST_SESSION'}


def test_aud01_an_admin_setting_a_password_is_recorded_without_the_password(fran):
    fran.patch('/users/U-BO', json={'password': 'a-new-secret-pass'})
    [entry] = fran.get('/audit', params={'action': 'USER_UPDATED'}).json()['entries']
    assert (entry['actor'], entry['entityId'], entry['after']['passwordReset']) == ('U-FRAN', 'U-BO', True)
    assert 'a-new-secret-pass' not in str(entry)


def test_aud01_changing_your_own_password_is_recorded_with_the_keys_it_revoked(ada, fran):
    key = ada.post('/me/tokens', json={'name': 'script'}).json()
    ada.post('/auth/password', json={'currentPassword': 'ada-demo-pass', 'newPassword': 'another-long-pass'})
    [entry] = fran.get('/audit', params={'action': 'PASSWORD_CHANGED'}).json()['entries']
    assert entry['actor'] == 'U-ADA' and key['id'] in entry['after']['revokedTokens']


def test_aud01_the_csv_has_the_same_facts(ada, fran):
    ada.post('/me/tokens', json={'name': 'script'}, headers={'X-Request-Id': 'trace-7'})
    rows = list(csv.DictReader(io.StringIO(fran.get('/audit', params={'format': 'csv', 'entity': 'api_token'}).text)))
    assert [(r['actor'], r['actorName'], r['requestId'], r['action']) for r in rows] == [('U-ADA', 'Ada Lindqvist', 'trace-7', 'TOKEN_CREATED')]
    assert rows[0]['via'].startswith('TK-')
