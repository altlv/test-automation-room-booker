"""Recurring bookings (REC-01..04). Each occurrence is an ordinary booking with a seriesId."""
from datetime import timedelta
import hashlib
import json

from . import audit
from .bookings import CHANGE_FIELDS, booking_json, load_row
from .db import new_id
from .errors import AppError, conflict, forbidden, not_found, rule, validation
from .rooms import room_row
from .timeutil import iso_utc, local_dt, parse_date

MAX_OCCURRENCES = 52
MODES = ('all_or_nothing', 'skip_conflicts')


def occurrence_dates(first, recurrence, horizon_end):
    if not isinstance(recurrence, dict):
        raise validation('recurrence is required: {"frequency": "daily"|"weekly", "weekdays": [...], "until" or "count"}', 'recurrence')
    unknown = set(recurrence) - {'frequency', 'weekdays', 'until', 'count'}
    if unknown:
        raise validation('Unknown recurrence field. Known: count, frequency, until, weekdays', 'recurrence')
    frequency = recurrence.get('frequency')
    if frequency not in ('daily', 'weekly'):
        raise validation('recurrence.frequency must be "daily" (weekdays) or "weekly"', 'recurrence.frequency')
    if frequency == 'weekly':
        weekdays = recurrence.get('weekdays')
        if not isinstance(weekdays, list) or not weekdays or any(type(d) is not int or not 0 <= d <= 6 for d in weekdays):
            raise validation('recurrence.weekdays must list weekday numbers, 0 = Monday ... 6 = Sunday', 'recurrence.weekdays')
        days = set(weekdays)
    else:
        days = {0, 1, 2, 3, 4}
    until, count = recurrence.get('until'), recurrence.get('count')
    if (until is None) == (count is None):
        raise validation('Give exactly one of recurrence.until or recurrence.count', 'recurrence')
    if count is not None and (type(count) is not int or not 1 <= count <= MAX_OCCURRENCES):
        raise validation(f'recurrence.count must be 1 to {MAX_OCCURRENCES}', 'recurrence.count')
    last = parse_date(until, 'recurrence.until') if until is not None else None
    if last is not None and last < first:
        raise validation('recurrence.until must not be before date', 'recurrence.until')
    if last is not None and last > horizon_end:
        raise rule('SERIES_BEYOND_HORIZON', f'The series must end by {horizon_end.isoformat()} (the booking horizon)')
    dates, day = [], first
    while (count is None or len(dates) < count) and (last is None or day <= last):
        if day.weekday() in days:
            dates.append(day)
            if len(dates) > MAX_OCCURRENCES:
                raise validation(f'A series can have at most {MAX_OCCURRENCES} occurrences', 'recurrence')
        day += timedelta(days=1)
        if day > horizon_end and (count is None or len(dates) < count):
            if count is not None:
                raise rule('SERIES_BEYOND_HORIZON', f'{count} occurrences do not fit before {horizon_end.isoformat()} (the booking horizon)')
            break
    return dates


def series_json(row):
    return {'id': row['id'], 'organizerId': row['organizer_id'], 'createdBy': row['created_by'], 'requestKey': row['request_key'],
            'rule': json.loads(row['rule']), 'mode': row['mode'], 'createdAt': row['created_at']}


class SeriesService:
    def __init__(self, store, settings, bookings):
        self.store, self.settings, self.bookings = store, settings, bookings

    def create(self, actor, payload):
        actor.require_write()
        payload = dict(payload)
        recurrence = payload.pop('recurrence', None)
        mode = payload.pop('mode', 'all_or_nothing')
        if mode not in MODES:
            raise validation(f"mode must be one of: {', '.join(MODES)}", 'mode')
        key = payload.get('requestKey')
        if not isinstance(key, str) or not key.strip():
            raise validation('requestKey is required and must be a non-empty string', 'requestKey')
        first = parse_date(payload.get('date'))
        with self.store.write() as connection:
            room = room_row(connection, payload.get('roomId') or '')
            today = self.settings.clock.local(room['time_zone']).date()
            dates = occurrence_dates(first, recurrence, today + timedelta(days=self.settings.horizon_days))
            fingerprint = hashlib.sha256(json.dumps([payload, recurrence, mode], sort_keys=True).encode()).hexdigest()
            existing = connection.execute('SELECT * FROM series WHERE request_key = ?', (key,)).fetchone()
            if existing is not None:
                if existing['fingerprint'] != fingerprint or existing['created_by'] != actor.id:
                    raise conflict('IDEMPOTENCY_KEY_REUSED', 'This requestKey was already used for a different series')
                return self._result(connection, actor, existing, []), False
            series_id = new_id(connection, 'SR', self.settings)
            organizer = self.bookings._organizer(connection, actor, payload.get('organizerId'))['id']
            connection.execute('INSERT INTO series VALUES (?,?,?,?,?,?,?,?)',
                               (series_id, organizer, actor.id, key, fingerprint,
                                json.dumps(recurrence | {'start': payload.get('start'), 'end': payload.get('end')}), mode,
                                iso_utc(self.settings.clock.now())))
            created, skipped = [], []
            for n, day in enumerate(dates, 1):
                occurrence = payload | {'date': day.isoformat(), 'requestKey': f'{key}#{n}'}
                try:
                    created.append(self.bookings.create_in(connection, actor, occurrence, series_id=series_id)[0])
                except AppError as exc:
                    if exc.status in (400, 403, 404) and not created and n == 1:
                        raise           # the request itself is invalid, not one date
                    skipped.append({'date': day.isoformat(), 'code': exc.code, 'message': exc.message})
            if skipped and (mode == 'all_or_nothing' or not created):
                raise conflict('SERIES_CONFLICT', f'{len(skipped)} of {len(dates)} occurrences cannot be booked; nothing was created',
                               skipped)
            row = connection.execute('SELECT * FROM series WHERE id = ?', (series_id,)).fetchone()
            audit.record(connection, self.settings, actor, 'SERIES_CREATED', 'series', series_id, None,
                         {'organizerId': organizer, 'occurrences': [b['id'] for b in created], 'skipped': skipped})
            return self._result(connection, actor, row, skipped), True

    def _result(self, connection, actor, row, skipped):
        bookings = [booking_json(connection, b, actor, self.settings) for b in connection.execute(
            'SELECT * FROM bookings WHERE series_id = ? ORDER BY date, start_min', (row['id'],))]
        return {'series': series_json(row), 'bookings': bookings, 'skipped': skipped}

    def get(self, actor, series_id):
        with self.store.read() as connection:
            return self._result(connection, actor, self._row(connection, series_id), [])

    def _row(self, connection, series_id):
        row = connection.execute('SELECT * FROM series WHERE id = ?', (series_id,)).fetchone()
        if row is None:
            raise not_found('SERIES_NOT_FOUND', 'Series not found')
        return row

    def _targets(self, connection, actor, series_id, scope, from_booking_id):
        """Future, changeable occurrences selected by scope (REC-03). Past occurrences are never touched."""
        row = self._row(connection, series_id)
        if not actor.acts_for(row['organizer_id']):
            raise forbidden('Only the organizer, their delegates or facility admins can change this series')
        if scope not in ('all', 'following'):
            raise validation('scope must be "all" or "following"; change a single occurrence through /bookings/{id}', 'scope')
        occurrences = connection.execute("SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id "
                                         "JOIN buildings bl ON bl.id = r.building_id WHERE b.series_id = ? "
                                         "AND b.status IN ('pending','active') ORDER BY b.date", (series_id,)).fetchall()
        if scope == 'following':
            anchor = load_row(connection, from_booking_id or '')
            if anchor['series_id'] != series_id:
                raise validation('fromBookingId must be an occurrence of this series', 'fromBookingId')
            occurrences = [o for o in occurrences if o['date'] >= anchor['date']]
        return [o for o in occurrences if local_dt(o['date'], o['start_min']) > self.settings.clock.local(o['time_zone'])]

    def update(self, actor, series_id, scope, from_booking_id, changes):
        actor.require_write()
        if 'date' in changes:
            raise validation('date cannot be changed for several occurrences at once', 'date')
        unknown = set(changes) - CHANGE_FIELDS
        if unknown or not changes:
            raise validation(f"Give one or more of: {', '.join(sorted(CHANGE_FIELDS - {'date'}))}")
        with self.store.write() as connection:
            targets = self._targets(connection, actor, series_id, scope, from_booking_id)
            updated, failures = [], []
            for occurrence in targets:
                try:
                    updated.append(self.bookings.update_in(connection, actor, occurrence['id'], changes))
                except AppError as exc:
                    failures.append({'bookingId': occurrence['id'], 'date': occurrence['date'], 'code': exc.code, 'message': exc.message})
            if failures:
                raise conflict('SERIES_CONFLICT', f'{len(failures)} occurrence(s) cannot take this change; nothing was changed', failures)
            return {'seriesId': series_id, 'bookings': updated}

    def cancel(self, actor, series_id, scope, from_booking_id, note=None):
        actor.require_write()
        with self.store.write() as connection:
            targets = self._targets(connection, actor, series_id, scope, from_booking_id)
            return {'seriesId': series_id,
                    'bookings': [self.bookings.cancel_in(connection, actor, o['id'], note) for o in targets]}
