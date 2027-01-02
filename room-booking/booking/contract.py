"""The response contract (API-11): a JSON Schema for every documented response, added to the generated OpenAPI spec.

FastAPI generates request schemas from the route signatures, but these routes return plain dicts, so the generated spec
says nothing about responses. This module fills that in. The schemas are written from the JSON-building functions
(booking_json, room_json, user_json, ...) and are strict: an object may not carry a field the schema does not list.
That is what makes them useful as a test oracle: a leaked field (say, a private booking's attendees) or a renamed one
fails the contract tests in tests/test_contract.py, which validate every response the pytest suite produces.
"""
import copy

from .audit import CATEGORIES, CATEGORY
from .configuration import RULES
from .model import PERMISSIONS
from .rooms import REASONS

DATE = {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}$'}
TIME = {'type': 'string', 'pattern': r'^\d{2}:\d{2}$'}
STAMP = {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$'}     # UTC, seconds (iso_utc)
MINUTE_STAMP = {'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}[+-]\d{2}:\d{2}$'}
STR, INT, BOOL, NUM = {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}, {'type': 'number'}
ROLE = {'enum': ['employee', 'assistant', 'admin', 'auditor']}
BOOKING_STATUS = {'enum': ['pending', 'active', 'checked_in', 'cancelled', 'released', 'rejected']}
WAITLIST_STATUS = {'enum': ['waiting', 'offered', 'claimed', 'expired', 'left']}
SUPPORT_STATUS = {'enum': ['open', 'answered', 'closed']}
TOPIC = {'enum': ['BOOKING', 'ROOM', 'ACCOUNT', 'OTHER']}
NOTIFICATION_TYPE = {'enum': ['BOOKING_CREATED', 'BOOKING_CHANGED', 'BOOKING_CANCELLED', 'BOOKING_APPROVED', 'BOOKING_REJECTED',
                              'BOOKING_PENDING', 'BOOKING_RELEASED', 'BOOKING_REMINDER', 'WAITLIST_OFFER', 'WAITLIST_CHANGED', 'SUPPORT_NEW',
                              'SUPPORT_REPLY', 'PERMISSIONS_CHANGED', 'PASSWORD_RESET', 'DELEGATION_CHANGED']}


def null(schema):
    """The schema, or null."""
    return {'anyOf': [schema, {'type': 'null'}]}


def ref(name):
    return {'$ref': f'#/components/schemas/{name}'}


def arr(items):
    return {'type': 'array', 'items': items}


def obj(required, optional=None, **extra):
    """A closed object: every key in `required` must be present, keys in `optional` may be, nothing else is allowed."""
    props = {**required, **(optional or {})}
    return {'type': 'object', 'properties': props, 'required': sorted(required), 'additionalProperties': False, **extra}


def extend(name, required=None, optional=None):
    base = copy.deepcopy(SCHEMAS[name])
    base['properties'].update(required or {}, **(optional or {}))
    base['required'] = sorted(set(base['required']) | set(required or {}))
    return base


def page(key, item, **more):
    return obj({key: arr(item), 'nextCursor': null(STR), 'total': INT, **more})


USER_REF = obj({'id': STR, 'username': STR, 'displayName': STR})
BOOKING_DETAIL = {'title': STR, 'attendees': arr(obj({'id': STR, 'displayName': STR})), 'requestKey': null(STR), 'cancelNote': null(STR)}

SCHEMAS = {
    'Error': obj({'error': obj({'code': {'type': 'string', 'pattern': r'^[A-Z][A-Z_]*$'}, 'message': STR,
                                'requestId': null({'type': 'string', 'pattern': r'^[A-Za-z0-9._-]{1,64}$'})},
                               {'details': arr({'type': 'object'})})}),
    'UserRef': USER_REF,
    'User': obj({'id': STR, 'username': STR, 'displayName': STR, 'role': ROLE, 'active': BOOL, 'createdAt': STAMP,
                 'deactivatedAt': null(STAMP)},
                {'delegates': arr(ref('UserRef')), 'delegators': arr(ref('UserRef')), 'permissions': arr({'enum': list(PERMISSIONS)}),
                 # Only for facility admins, on the list of accounts and after a change (AUTH-09).
                 'lastSignInAt': null(STAMP), 'lockedUntil': null(STAMP)}),
    'Building': obj({'id': STR, 'name': STR, 'address': STR, 'timeZone': STR,
                     'openingHours': obj({d: null({'type': 'array', 'items': TIME, 'minItems': 2, 'maxItems': 2})
                                          for d in ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')})}),
    'RoomPolicies': obj({'maxDurationMinutes': INT, 'requiresApproval': BOOL,
                         'bufferMinutes': INT, 'checkInRequired': BOOL}),
    'Floor': obj({'buildingId': STR, 'buildingName': STR, 'id': INT, 'name': STR, 'active': BOOL, 'roomCount': INT}),
    'Room': obj({'id': STR, 'buildingId': STR, 'buildingName': STR, 'timeZone': STR, 'name': STR, 'floor': INT, 'floorName': STR,
                 'capacity': INT, 'sizeM2': null(INT), 'notes': STR, 'equipment': arr(STR), 'accessibility': arr(STR), 'policies': ref('RoomPolicies'),
                 'active': BOOL, 'activeFrom': null(DATE), 'activeTo': null(DATE), 'bookable': BOOL,
                 'offLimitsFrom': null({'type': 'string', 'pattern': r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$'})},
                # Only on GET /rooms with a date and time: whether the room is free then, and why not (ROOM-03).
                {'available': BOOL, 'unavailableReason': null({'enum': list(REASONS)})}),
    # A booking. The four detail fields come together or not at all: a private booking seen by someone who is not
    # its organizer, delegate, attendee, admin or auditor has none of them (BK-09).
    'Booking': obj({'id': STR, 'roomId': STR, 'roomName': STR, 'buildingId': STR, 'timeZone': STR, 'private': BOOL,
                    'organizerId': STR, 'organizerAlias': STR, 'createdBy': STR, 'requestedBy': STR, 'createdByName': STR, 'started': BOOL, 'over': BOOL, 'attendeeCount': INT, 'date': DATE,
                    'start': TIME, 'end': TIME, 'status': BOOKING_STATUS, 'version': INT, 'seriesId': null(STR),
                    'checkInRequired': BOOL, 'cancelReason': null(STR), 'createdAt': STAMP, 'updatedAt': STAMP,
                    'cancelledAt': null(STAMP), 'checkedInAt': null(STAMP), 'releasedAt': null(STAMP),
                    'decidedBy': null(STR), 'decidedAt': null(STAMP), 'checkInOpensAt': TIME, 'checkInOpen': BOOL},
                   {'originalEnd': TIME, **BOOKING_DETAIL},
                   dependentRequired={k: sorted(set(BOOKING_DETAIL) - {k}) for k in BOOKING_DETAIL}),
    'Closure': obj({'id': STR, 'buildingId': STR, 'name': STR, 'date': DATE, 'start': null(TIME), 'end': null(TIME),
                    'wholeDay': BOOL, 'createdBy': STR, 'createdAt': STAMP}),
    'Maintenance': obj({'id': STR, 'roomId': STR, 'date': DATE, 'start': TIME, 'end': TIME, 'reason': STR, 'active': BOOL,
                        'createdBy': STR, 'createdAt': STAMP}),
    'RoomDay': obj({'room': ref('Room'), 'date': DATE, 'openingHours': null(obj({'open': TIME, 'close': TIME})),
                    'unavailableReason': null({'enum': ['inactive', 'outside-dates', 'not-bookable']}),
                    'bookings': arr(ref('Booking')),
                    'maintenance': arr(obj({'id': STR, 'start': TIME, 'end': TIME, 'reason': STR})),
                    'closures': arr(obj({'id': STR, 'name': STR, 'start': null(TIME), 'end': null(TIME)})),
                    'free': arr(obj({'start': TIME, 'end': TIME}))}),
    'WaitlistEntry': obj({'id': STR, 'roomId': STR, 'roomName': STR, 'buildingId': STR, 'userId': STR, 'contactName': STR,
                          'date': DATE, 'start': TIME,
                          'end': TIME, 'status': WAITLIST_STATUS, 'position': INT, 'offeredUntil': null(STAMP),
                          'bookingId': null(STR), 'createdAt': STAMP}),
    'Notification': obj({'id': STR, 'recipientId': STR, 'type': NOTIFICATION_TYPE, 'bookingId': null(STR), 'subject': STR,
                         'body': STR, 'createdAt': STAMP, 'readAt': null(STAMP), 'supportRequestId': null(STR)}),
    'SupportRequestSummary': obj({'id': STR, 'requesterId': STR, 'requesterName': null(STR), 'topic': TOPIC, 'subject': STR,
                                  'status': SUPPORT_STATUS, 'bookingId': null(STR), 'roomId': null(STR), 'roomName': null(STR),
                                  'resolution': null(STR), 'createdAt': STAMP, 'updatedAt': STAMP, 'closedAt': null(STAMP),
                                  'closedBy': null(STR), 'requestKey': null(STR), 'version': INT, 'messageCount': INT,
                                  'lastFromAdmin': BOOL}),
    'AuditEntry': obj({'seq': INT, 'at': STAMP, 'actor': STR, 'actorName': null(STR), 'via': null(STR), 'requestId': null(STR),
                       'category': {'enum': list(CATEGORIES)}, 'action': {'enum': sorted(CATEGORY)},
                       'entity': STR, 'entityId': null(STR), 'before': null({'type': 'object'}),
                       'after': null({'type': 'object'})}),
    'Series': obj({'id': STR, 'organizerId': STR, 'createdBy': STR, 'requestKey': null(STR), 'rule': {'type': 'object'},
                   'mode': {'enum': ['all_or_nothing', 'skip_conflicts']}, 'createdAt': STAMP}),
    'Session': obj({'id': STR, 'title': STR, 'capacity': INT, 'activeCount': INT, 'remainingSeats': INT}),
    'Reservation': obj({'id': STR, 'sessionId': STR, 'attendeeAlias': STR, 'requestKey': STR,
                        'status': {'enum': ['active', 'cancelled']}, 'createdAt': STAMP}),
}
SCHEMAS['SupportRequest'] = extend('SupportRequestSummary', {'messages': arr(obj(
    {'id': STR, 'authorId': STR, 'authorName': null(STR), 'fromAdmin': BOOL, 'body': STR, 'createdAt': STAMP}))})
SCHEMAS['RoomUpdate'] = extend('Room', {'movedBookings': arr(STR), 'cancelledBookings': arr(STR)})
SCHEMAS['UserUpdate'] = extend('User', {'cancelledBookings': arr(STR)})

RULE_VALUES = obj({name: INT for name in RULES})
CONFIGURATION = obj({'rules': RULE_VALUES, 'defaults': RULE_VALUES,
                     'limits': obj({name: obj({'min': INT, 'max': INT, 'step': INT}) for name in RULES})})
ROOM_CHANGE = obj({'room': ref('Room'), 'movedBookings': arr(STR), 'cancelledBookings': arr(STR)})
SESSION = {'user': ref('User'), 'csrfToken': STR}
REPORT_ROW = {'roomId': STR, 'roomName': STR}
NOSHOW = obj({'id': STR, 'name': STR, 'checkedIn': INT, 'released': INT, 'noShowPercent': null(NUM)})
SLOT = {'roomId': STR, 'roomName': STR, 'date': DATE, 'start': TIME, 'end': TIME}
SERIES_RESULT = obj({'series': ref('Series'), 'bookings': arr(ref('Booking')),
                     'skipped': arr(obj({'date': DATE, 'code': STR, 'message': STR}))})
SERIES_CHANGE = obj({'seriesId': STR, 'bookings': arr(ref('Booking'))})
CSV = {'text/csv': {'type': 'string'}}
CLOCK = obj({'now': MINUTE_STAMP, 'frozen': BOOL})

# (method, path) -> {status: schema}. A status not listed here is a contract failure, except error statuses, which may
# be any 4xx/5xx with the Error body. A dict with a media type as key describes a non-JSON body (only its type is checked).
RESPONSES = {
    ('get', '/api/v1/health'): {200: obj({'status': {'const': 'ok'}, 'database': {'const': 'ok'}, 'schemaVersion': STR}),
                                503: obj({'status': {'const': 'unavailable'}, 'database': {'const': 'unavailable'}})},
    ('get', '/api/v1/config'): {200: obj({'now': MINUTE_STAMP, 'today': DATE, 'clockFrozen': BOOL, 'testApi': BOOL,
                                          'buildings': arr(ref('Building')),
                                          'rules': obj({'slotMinutes': INT, 'maxDurationMinutes': INT, 'horizonDays': INT,
                                                        'quotaActiveBookings': INT, 'quotaDailyMinutes': INT,
                                                        'approvalAbove': INT})})},
    ('get', '/api/v1/metrics'): {200: {'text/plain': {'type': 'string'}}},
    ('post', '/api/v1/auth/login'): {200: obj(SESSION)},
    ('post', '/api/v1/auth/logout'): {200: obj({'signedOut': {'const': True}})},
    ('get', '/api/v1/auth/me'): {200: obj({'user': ref('User'), 'csrfToken': null(STR)})},
    ('post', '/api/v1/auth/password'): {200: obj({'changed': BOOL, 'otherSessionsEnded': BOOL, 'apiTokensRevoked': BOOL})},
    ('get', '/api/v1/me/tokens'): {200: obj({'tokens': arr(obj({'id': STR, 'name': STR, 'createdAt': STAMP,
                                                               'lastUsedAt': null(STAMP), 'revokedAt': null(STAMP)}))})},
    ('post', '/api/v1/me/tokens'): {201: obj({'id': STR, 'name': STR, 'token': {'type': 'string', 'pattern': '^rbt_'},
                                              'note': STR})},
    ('delete', '/api/v1/me/tokens/{token_id}'): {200: obj({'id': STR, 'revoked': {'const': True}})},
    ('get', '/api/v1/me/notifications'): {200: page('notifications', ref('Notification'), unread=INT)},
    ('post', '/api/v1/me/notifications/read-all'): {200: page('notifications', ref('Notification'), unread=INT)},
    ('post', '/api/v1/me/notifications/{notification_id}/read'): {200: ref('Notification')},
    ('get', '/api/v1/me/notification-preferences'): {200: obj({'preferences': arr(obj(
        {'type': NOTIFICATION_TYPE, 'enabled': BOOL, 'mandatory': BOOL}))})},
    ('put', '/api/v1/me/notification-preferences'): {200: obj({'preferences': arr(obj(
        {'type': NOTIFICATION_TYPE, 'enabled': BOOL, 'mandatory': BOOL}))})},
    ('get', '/api/v1/me/calendar-feed'): {200: obj({'feedUrl': {'type': 'string', 'pattern': r'^/calendar/[^/]+\.ics$'}})},
    ('post', '/api/v1/me/calendar-feed'): {200: obj({'feedUrl': {'type': 'string', 'pattern': r'^/calendar/[^/]+\.ics$'}})},
    ('get', '/api/v1/me/waitlist'): {200: obj({'entries': arr(ref('WaitlistEntry'))})},
    ('get', '/api/v1/users/directory'): {200: obj({'users': arr(obj({'id': STR, 'username': STR, 'displayName': STR}, {'canBook': BOOL}))})},
    ('get', '/api/v1/users'): {200: page('users', ref('User'))},
    ('post', '/api/v1/users'): {201: ref('User')},
    ('patch', '/api/v1/users/{user_id}'): {200: ref('UserUpdate')},
    ('get', '/api/v1/buildings'): {200: obj({'buildings': arr(ref('Building'))})},
    ('get', '/api/v1/buildings/{building_id}'): {200: ref('Building')},
    ('patch', '/api/v1/buildings/{building_id}'): {200: ref('Building')},
    ('get', '/api/v1/buildings/{building_id}/schedule'): {200: obj({'building': ref('Building'), 'date': DATE,
                                                                    'rooms': arr(ref('RoomDay'))})},
    ('get', '/api/v1/floors'): {200: obj({'floors': arr(ref('Floor'))})},
    ('post', '/api/v1/buildings/{building_id}/floors'): {201: ref('Floor')},
    ('patch', '/api/v1/buildings/{building_id}/floors/{floor_id}'): {200: ref('Floor')},
    ('get', '/api/v1/closures'): {200: obj({'closures': arr(ref('Closure'))})},
    ('post', '/api/v1/buildings/{building_id}/closures'): {201: obj({'closure': ref('Closure'), 'cancelledBookings': arr(STR)})},
    ('delete', '/api/v1/closures/{closure_id}'): {200: ref('Closure')},
    # suggestions: only when no room fits; at most 3 (ROOM-04). 'missing' names the one feature a room lacks.
    ('get', '/api/v1/rooms'): {200: obj({'rooms': arr(ref('Room')), 'similar': BOOL}, {'suggestions': {**arr(obj(
        {**SLOT, 'type': {'enum': ['other-time', 'missing-feature']}}, {'missing': STR})), 'maxItems': 3}})},
    ('post', '/api/v1/rooms'): {201: ref('Room')},
    ('get', '/api/v1/settings'): {200: CONFIGURATION},
    ('patch', '/api/v1/settings'): {200: CONFIGURATION},
    ('get', '/api/v1/rooms/{room_id}'): {200: ref('Room')},
    ('patch', '/api/v1/rooms/{room_id}'): {200: ref('RoomUpdate')},
    ('post', '/api/v1/rooms/{room_id}/deactivate'): {200: ROOM_CHANGE},
    ('post', '/api/v1/rooms/{room_id}/activate'): {200: ROOM_CHANGE},
    ('get', '/api/v1/rooms/{room_id}/schedule'): {200: ref('RoomDay')},
    ('get', '/api/v1/rooms/{room_id}/week'): {200: obj({'roomId': STR, 'weekStart': DATE,
                                                        'days': {**arr(ref('RoomDay')), 'minItems': 7, 'maxItems': 7}})},
    ('get', '/api/v1/rooms/{room_id}/maintenance'): {200: obj({'maintenance': arr(ref('Maintenance'))})},
    ('post', '/api/v1/rooms/{room_id}/maintenance'): {201: obj({'maintenance': ref('Maintenance'),
                                                               'overlappingBookings': arr(ref('Booking')),
                                                               'cancelledBookings': arr(STR)})},
    ('delete', '/api/v1/maintenance/{block_id}'): {200: ref('Maintenance')},
    ('get', '/api/v1/find-time'): {200: obj({'slots': {**arr(obj(SLOT)), 'maxItems': 10}})},
    ('get', '/api/v1/bookings'): {200: page('bookings', ref('Booking'), unfilteredTotal=INT, similar=BOOL)},
    # 201 for a new booking; 200 when the same Idempotency-Key is replayed (API-04).
    ('post', '/api/v1/bookings'): {201: ref('Booking'), 200: ref('Booking')},
    ('get', '/api/v1/bookings/{booking_id}'): {200: ref('Booking')},
    ('patch', '/api/v1/bookings/{booking_id}'): {200: ref('Booking')},
    ('get', '/api/v1/bookings/{booking_id}/other-rooms'): {200: obj({'rooms': {**arr(obj({'roomId': STR, 'roomName': STR, 'capacity': INT, 'requiresApproval': BOOL})), 'maxItems': 3}})},
    ('post', '/api/v1/bookings/{booking_id}/cancel'): {200: ref('Booking')},
    ('post', '/api/v1/bookings/{booking_id}/approve'): {200: ref('Booking')},
    ('post', '/api/v1/bookings/{booking_id}/reject'): {200: ref('Booking')},
    ('post', '/api/v1/bookings/{booking_id}/check-in'): {200: ref('Booking')},
    ('post', '/api/v1/bookings/{booking_id}/end'): {200: ref('Booking')},
    ('get', '/api/v1/bookings/{booking_id}/history'): {200: obj({'bookingId': STR, 'entries': arr(ref('AuditEntry'))})},
    ('get', '/api/v1/bookings/{booking_id}/calendar.ics'): {200: {'text/calendar': {'type': 'string'}}},
    ('post', '/api/v1/series'): {201: SERIES_RESULT, 200: SERIES_RESULT},
    ('get', '/api/v1/series/{series_id}'): {200: SERIES_RESULT},
    ('patch', '/api/v1/series/{series_id}'): {200: SERIES_CHANGE},
    ('post', '/api/v1/series/{series_id}/cancel'): {200: SERIES_CHANGE},
    ('get', '/api/v1/waitlist'): {200: page('entries', ref('WaitlistEntry'), unfilteredTotal=INT)},
    ('patch', '/api/v1/waitlist/{entry_id}'): {200: ref('WaitlistEntry')},
    ('post', '/api/v1/waitlist'): {201: ref('WaitlistEntry'), 200: ref('WaitlistEntry')},
    ('post', '/api/v1/waitlist/{entry_id}/claim'): {201: ref('Booking')},
    ('delete', '/api/v1/waitlist/{entry_id}'): {200: ref('WaitlistEntry')},
    ('post', '/api/v1/support/requests'): {201: ref('SupportRequest'), 200: ref('SupportRequest')},
    ('get', '/api/v1/me/support-requests'): {200: page('requests', ref('SupportRequestSummary'))},
    ('get', '/api/v1/support/inbox'): {200: page('requests', ref('SupportRequestSummary'), hiddenClosed=INT, unfilteredTotal=INT)},
    ('get', '/api/v1/support/requests/{request_id}'): {200: ref('SupportRequest')},
    ('post', '/api/v1/support/requests/{request_id}/messages'): {200: ref('SupportRequest')},
    ('post', '/api/v1/support/requests/{request_id}/close'): {200: ref('SupportRequest')},
    ('post', '/api/v1/support/requests/{request_id}/reopen'): {200: ref('SupportRequest')},
    ('get', '/api/v1/reports/utilization'): {200: obj({'from': DATE, 'to': DATE, 'rows': arr(obj(
        {**REPORT_ROW, 'buildingId': STR, 'openMinutes': INT, 'bookedMinutes': INT, 'bookedPercent': null(NUM),
         'checkedInMinutes': INT, 'checkedInPercent': null(NUM)}))}), 'csv': CSV},
    ('get', '/api/v1/reports/no-shows'): {200: obj({'from': DATE, 'to': DATE, 'rooms': arr(NOSHOW),
                                                    'organizers': arr(NOSHOW)}), 'csv': CSV},
    ('get', '/api/v1/reports/right-sizing'): {200: obj({'from': DATE, 'to': DATE, 'rows': arr(obj(
        {**REPORT_ROW, 'capacity': INT, 'bookings': INT, 'undersizedBookings': INT, 'undersizedPercent': null(NUM)}))}),
        'csv': CSV},
    ('get', '/api/v1/audit'): {200: page('entries', ref('AuditEntry'), unfilteredTotal=INT), 'csv': CSV},
    ('get', '/api/v1/audit/event-types'): {200: obj({'categories': arr(obj({'id': {'enum': list(CATEGORIES)}, 'actions': arr({'enum': sorted(CATEGORY)})}))})},
    ('get', '/api/v1/sessions'): {200: obj({'sessions': arr(ref('Session'))})},
    ('post', '/api/v1/reservations'): {201: ref('Reservation'), 200: ref('Reservation')},
    ('get', '/api/v1/reservations/{reservation_id}'): {200: ref('Reservation')},
    ('post', '/api/v1/reservations/{reservation_id}/cancel'): {200: ref('Reservation')},
    ('post', '/api/v1/test/reset'): {200: obj({'reset': {'const': True}, 'profile': STR})},
    ('get', '/api/v1/test/clock'): {200: CLOCK},
    ('post', '/api/v1/test/clock'): {200: CLOCK},
    ('post', '/api/v1/test/jobs/{name}/run'): {200: obj({'job': STR, 'changed': arr(STR)})},
    ('get', '/api/v1/test/outbox'): {200: obj({'notifications': arr(ref('Notification'))})},
    ('delete', '/api/v1/test/outbox'): {200: obj({'cleared': {'const': True}})},
    ('post', '/api/v1/test/session'): {200: obj({**SESSION, 'apiToken': {'type': 'string', 'pattern': '^rbt_'},
                                                 'session': STR})},
}


def enrich(spec):
    """Put the response schemas into a generated OpenAPI document (in place) and return it.

    FastAPI's own 422 entries are dropped: this API answers validation failures with 400 and the Error body (API-05).
    Every operation gets a `default` response with the Error body for any 4xx/5xx.
    """
    spec.setdefault('components', {}).setdefault('schemas', {}).update(copy.deepcopy(SCHEMAS))
    for path, operations in spec['paths'].items():
        for method, operation in operations.items():
            documented = RESPONSES.get((method, path))
            if documented is None:
                raise KeyError(f'no response contract for {method.upper()} {path} (add it to booking/contract.py)')
            responses = {}
            for status, schema in documented.items():
                if status == 'csv':
                    responses['200']['content'].update({k: {'schema': v} for k, v in schema.items()})
                    continue
                is_media = isinstance(schema, dict) and all('/' in k for k in schema)
                content = {k: {'schema': v} for k, v in schema.items()} if is_media else {'application/json': {'schema': schema}}
                responses[str(status)] = {'description': 'Success' if status < 400 else 'Service unavailable', 'content': content}
            responses['default'] = {'description': 'Error (any 4xx or 5xx)',
                                    'content': {'application/json': {'schema': ref('Error')}}}
            operation['responses'] = responses
    spec['components']['schemas'] = {k: v for k, v in spec['components']['schemas'].items()
                                     if k not in ('HTTPValidationError', 'ValidationError')}
    return spec
