"""Buildings and rooms ROOM-01..08, search SRCH-01..07, calendar views CAL-01..03."""
from .conftest import MONDAY, SATURDAY, TUESDAY, assert_error, booking


def ids(api, **params):
    return [r['id'] for r in api.get('/rooms', params=params).json()['rooms']]


def test_room08_seeded_rooms_keep_ids_and_capacities(ada):
    rooms = {r['id']: r for r in ada.get('/rooms').json()['rooms']}
    assert {k: rooms[k]['capacity'] for k in ('R-ATLAS', 'R-BOREAL', 'R-CEDAR', 'R-DUNE', 'R-EMBER')} == \
           {'R-ATLAS': 4, 'R-BOREAL': 8, 'R-CEDAR': 12, 'R-DUNE': 2, 'R-EMBER': 20}
    assert rooms['R-DUNE']['equipment'] == ['phone'] and rooms['R-DUNE']['policies']['checkInRequired'] is False
    assert len(rooms) == 9
    assert_error(ada.get('/rooms/R-NOPE'), 404, 'ROOM_NOT_FOUND')


def test_room02_buildings_have_time_zones_and_opening_hours(ada):
    buildings = {b['id']: b for b in ada.get('/buildings').json()['buildings']}
    assert {k: v['timeZone'] for k, v in buildings.items()} == {'B-HQ': 'Europe/Berlin', 'B-NORTH': 'Europe/Helsinki', 'B-WEST': 'Europe/London'}
    for b in buildings.values():                                                       # ROOM-07: 07:00-21:30 on open days
        assert b['openingHours'] == dict.fromkeys(('mon', 'tue', 'wed', 'thu', 'fri'), ['07:00', '21:30']) | {'sat': None, 'sun': None}


def test_srch05_best_fit_order(ada):
    assert ids(ada, minCapacity=3, buildingId='B-HQ') == ['R-ATLAS', 'R-BOREAL', 'R-CEDAR', 'R-EMBER']


def test_srch01_srch06_filters(ada):  # and ROOM-03: rooms have accessibility attributes, and search filters on them
    assert ids(ada, minCapacity=12, buildingId='B-HQ') == ['R-CEDAR', 'R-EMBER']
    assert ids(ada, equipment='projector,whiteboard') == ['R-MILL', 'R-CEDAR', 'R-AURORA', 'R-EMBER']
    assert ids(ada, accessibility='adjustable-table') == ['R-CEDAR', 'R-AURORA']
    assert ids(ada, buildingId='B-WEST', floor=1) == ['R-KILN']
    assert ids(ada, equipment='phone', minCapacity=3) == []
    assert_error(ada.get('/rooms', params={'equipment': 'teleporter'}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/rooms', params={'buildingId': 'B-NOPE'}), 404, 'BUILDING_NOT_FOUND')
    assert_error(ada.get('/rooms', params={'minCapacity': 0}), 400, 'VALIDATION_ERROR')


def test_srch02_availability_and_reasons(ada, fran):
    ada.post('/bookings', json=booking())
    rooms = {r['id']: r for r in ada.get('/rooms', params={'date': TUESDAY, 'start': '10:30', 'end': '11:30'}).json()['rooms']}
    assert (rooms['R-BOREAL']['available'], rooms['R-BOREAL']['unavailableReason']) == (False, 'booked')
    assert rooms['R-CEDAR']['available'] is True
    assert rooms['R-MILL']['available'] is True
    only = ids(ada, date=TUESDAY, start='10:30', end='11:30', onlyAvailable='true')
    assert 'R-BOREAL' not in only and 'R-CEDAR' in only
    fran.patch('/buildings/B-NORTH', json={'openingHours': {'tue': ['08:00', '18:00']}})
    evening = {r['id']: r['unavailableReason'] for r in ada.get('/rooms', params={'date': TUESDAY, 'start': '18:00', 'end': '19:00'}).json()['rooms']}
    assert evening['R-FJORD'] == 'outside-opening-hours' and evening['R-CEDAR'] is None


def test_srch04_suggestions_when_nothing_matches(ada, bo, fran):
    fran.post('/bookings', json=booking(requestKey='b'))
    fran.post('/bookings', json=booking(requestKey='c', roomId='R-CEDAR'))
    fran.post('/bookings', json=booking(requestKey='e', roomId='R-EMBER'))
    result = ada.get('/rooms', params={'buildingId': 'B-HQ', 'date': TUESDAY, 'start': '10:00', 'end': '11:00', 'minCapacity': 8,
                                       'equipment': 'whiteboard'}).json()
    assert not any(r['available'] for r in result['rooms'])
    assert result['suggestions'][0] == {'type': 'other-time', 'roomId': 'R-BOREAL', 'roomName': 'Boreal', 'date': TUESDAY, 'start': '11:00', 'end': '12:00'}
    assert len(result['suggestions']) <= 3


def test_srch04_missing_feature_suggestion(ada, fran):
    fran.post('/bookings', json=booking(requestKey='m', roomId='R-MILL', start='09:00', end='17:00'.replace('17', '13')))
    result = ada.get('/rooms', params={'buildingId': 'B-WEST', 'date': TUESDAY, 'start': '09:00', 'end': '10:00', 'equipment': 'projector'}).json()
    assert result['rooms'][0]['available'] is False
    kinds = [s['type'] for s in result['suggestions']]
    assert 'other-time' in kinds


def test_srch07_find_a_time(ada, fran):
    fran.post('/bookings', json=booking(requestKey='x', roomId='R-ATLAS', attendeeCount=2, date=MONDAY, start='08:15', end='09:00'))
    slots = ada.get('/find-time', params={'from': MONDAY, 'to': TUESDAY, 'duration': 60, 'roomIds': 'R-ATLAS'}).json()['slots']
    assert len(slots) == 10
    assert slots[0] == {'roomId': 'R-ATLAS', 'roomName': 'Atlas', 'date': MONDAY, 'start': '09:00', 'end': '10:00'}
    assert_error(ada.get('/find-time', params={'from': TUESDAY, 'to': MONDAY, 'duration': 60}), 400, 'VALIDATION_ERROR')
    assert_error(ada.get('/find-time', params={'from': MONDAY, 'to': TUESDAY, 'duration': 50}), 400, 'VALIDATION_ERROR')


def test_srch03_schedule_with_bookings_maintenance_and_gaps(ada, fran):
    ada.post('/bookings', json=booking(start='09:00', end='10:00'))
    fran.post('/bookings', json=booking(requestKey='K2', start='10:00', end='11:30'))
    cancelled = fran.post('/bookings', json=booking(requestKey='K3', start='15:00', end='16:00')).json()
    fran.post(f"/bookings/{cancelled['id']}/cancel")
    fran.post('/rooms/R-BOREAL/maintenance', json={'date': TUESDAY, 'start': '13:00', 'end': '14:00', 'reason': 'Screen repair'})
    day = ada.get('/rooms/R-BOREAL/schedule', params={'date': TUESDAY}).json()
    assert [(b['start'], b['end']) for b in day['bookings']] == [('09:00', '10:00'), ('10:00', '11:30')]
    assert [m['reason'] for m in day['maintenance']] == ['Screen repair']
    assert day['free'] == [{'start': '07:00', 'end': '09:00'}, {'start': '11:30', 'end': '13:00'}, {'start': '14:00', 'end': '21:30'}]
    weekend = ada.get('/rooms/R-BOREAL/schedule', params={'date': SATURDAY}).json()
    assert weekend['openingHours'] is None and weekend['free'] == []
    assert_error(ada.get('/rooms/R-BOREAL/schedule', params={'date': 'tomorrow'}), 400, 'VALIDATION_ERROR')


def test_nfr04_building_schedule_in_one_request(ada):
    data = ada.get('/buildings/B-HQ/schedule', params={'date': TUESDAY}).json()
    assert [r['room']['id'] for r in data['rooms']] == ['R-ATLAS', 'R-BOREAL', 'R-CEDAR', 'R-DUNE', 'R-EMBER']


def test_cal03_week_view(ada):
    ada.post('/bookings', json=booking(date='2027-01-07'))
    week = ada.get('/rooms/R-BOREAL/week', params={'date': '2027-01-07'}).json()
    assert week['weekStart'] == MONDAY and len(week['days']) == 7
    assert [len(d['bookings']) for d in week['days']] == [0, 0, 0, 1, 0, 0, 0]


def test_room04_admin_creates_and_edits_rooms(fran, ada):
    created = fran.post('/rooms', json={'id': 'R-HARBOUR', 'buildingId': 'B-HQ', 'name': 'Harbour', 'floor': 4, 'capacity': 6,
                                        'equipment': ['screen'], 'accessibility': ['step-free'], 'policies': {'bufferMinutes': 10}})
    assert created.status_code == 201 and created.json()['policies']['bufferMinutes'] == 10
    assert_error(fran.post('/rooms', json={'id': 'R-HARBOUR', 'buildingId': 'B-HQ', 'name': 'Again', 'floor': 1, 'capacity': 2}), 409, 'ROOM_EXISTS')
    assert_error(fran.post('/rooms', json={'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 0}), 400, 'VALIDATION_ERROR')
    assert_error(fran.post('/rooms', json={'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 2, 'equipment': ['laser']}), 400, 'VALIDATION_ERROR')
    assert_error(fran.post('/rooms', json={'buildingId': 'B-HQ', 'name': 'X', 'floor': 1, 'capacity': 2, 'colour': 'red'}), 400, 'UNKNOWN_FIELD')
    updated = fran.patch('/rooms/R-HARBOUR', json={'name': 'Harbour View', 'policies': {'requiresApproval': True}}).json()
    assert updated['name'] == 'Harbour View' and updated['policies']['requiresApproval'] and updated['policies']['bufferMinutes'] == 10
    assert ada.post('/bookings', json=booking(roomId='R-HARBOUR', attendeeCount=3)).json()['status'] == 'pending'


def test_room04_lowering_capacity_warns_about_bookings(fran, ada):
    big = ada.post('/bookings', json=booking(attendeeCount=7)).json()
    error = assert_error(fran.patch('/rooms/R-BOREAL', json={'capacity': 6}), 409, 'CAPACITY_BELOW_BOOKINGS')
    assert error['details'] == [{'bookingId': big['id']}]
    assert fran.get('/rooms/R-BOREAL').json()['capacity'] == 8
    assert fran.patch('/rooms/R-BOREAL?confirm=true', json={'capacity': 6}).json()['capacity'] == 6


def test_room05_deactivating_cancels_future_bookings(client, fran, ada, bo):
    a = ada.post('/bookings', json=booking(roomId='R-CEDAR')).json()
    b = bo.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K2', date='2027-01-06')).json()
    result = fran.post('/rooms/R-CEDAR/deactivate').json()
    assert sorted(result['cancelledBookings']) == sorted([a['id'], b['id']])
    assert fran.get(f"/bookings/{a['id']}").json()['cancelReason'] == 'ROOM_DEACTIVATED'
    assert len(client.get('/api/v1/test/outbox', params={'type': 'BOOKING_CANCELLED'}).json()['notifications']) == 2
    assert 'R-CEDAR' not in ids(ada)
    assert 'R-CEDAR' in ids(fran, includeInactive='true')
    assert_error(ada.get('/rooms', params={'includeInactive': 'true'}), 403, 'FORBIDDEN')
    assert_error(ada.post('/bookings', json=booking(roomId='R-CEDAR', requestKey='K3')), 422, 'ROOM_INACTIVE')
    fran.post('/rooms/R-CEDAR/activate')
    assert fran.get(f"/bookings/{a['id']}").json()['status'] == 'cancelled'
    assert 'R-CEDAR' in ids(ada)


def test_room06_maintenance_blocks_bookings(fran, ada):
    existing = ada.post('/bookings', json=booking(start='12:30', end='13:30')).json()
    result = fran.post('/rooms/R-BOREAL/maintenance', json={'date': TUESDAY, 'start': '12:00', 'end': '14:00', 'reason': 'Projector repair'})
    assert result.status_code == 201
    body = result.json()
    assert [b['id'] for b in body['overlappingBookings']] == [existing['id']] and body['cancelledBookings'] == []
    error = assert_error(ada.post('/bookings', json=booking(requestKey='K2', start='13:30', end='14:00')), 409, 'BOOKING_CONFLICT')
    assert error['details'][0]['conflictType'] == 'maintenance'
    fran.delete(f"/maintenance/{body['maintenance']['id']}")
    assert ada.post('/bookings', json=booking(requestKey='K2', start='13:30', end='14:00')).status_code == 201


def test_room06_maintenance_can_cancel_overlapping(fran, ada):
    existing = ada.post('/bookings', json=booking()).json()
    body = fran.post('/rooms/R-BOREAL/maintenance?cancelOverlapping=true',
                     json={'date': TUESDAY, 'start': '09:00', 'end': '12:00', 'reason': 'Deep clean'}).json()
    assert body['cancelledBookings'] == [existing['id']]
    assert fran.get(f"/bookings/{existing['id']}").json()['cancelReason'] == 'MAINTENANCE'


def test_building_opening_hours_can_be_changed(fran, ada):
    fran.patch('/buildings/B-HQ', json={'openingHours': {'mon': ['08:00', '18:00'], 'tue': ['08:00', '18:00'], 'wed': ['08:00', '18:00'],
                                                          'thu': ['08:00', '18:00'], 'fri': ['08:00', '14:00']}})
    assert_error(ada.post('/bookings', json=booking(start='18:00', end='19:00')), 422, 'OUTSIDE_OPENING_HOURS')
    assert_error(fran.patch('/buildings/B-HQ', json={'openingHours': {'mon': ['18:00', '08:00']}}), 400, 'VALIDATION_ERROR')
    assert_error(ada.patch('/buildings/B-HQ', json={'name': 'Mine'}), 403, 'FORBIDDEN')
