"""Reports (RPT-01..04). CSV output carries exactly the numbers of the JSON report."""
import csv
from datetime import datetime, timedelta
import io

from .audit import safe_cell
from .errors import validation
from .rooms import ROOM_SQL, opening, within_dates
from .timeutil import local_dt, parse_date


def _range(date_from, date_to):
    first, last = parse_date(date_from, 'from'), parse_date(date_to, 'to')
    if last < first:
        raise validation('to must not be before from', 'to')
    if (last - first).days > 366:
        raise validation('A report can cover at most 366 days', 'to')
    return first, last


def _pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def _rooms(connection, building_id, room_id):
    sql, params = ROOM_SQL + ' WHERE 1 = 1', []
    if building_id:
        sql += ' AND r.building_id = ?'; params.append(building_id)
    if room_id:
        sql += ' AND r.id = ?'; params.append(room_id)
    return connection.execute(sql + ' ORDER BY b.name, r.floor, r.name', params).fetchall()


def _open_minutes(connection, room, first, last):
    total, day = 0, first
    while day <= last:
        hours = opening(room, day) if within_dates(room, day) else None                # ROOM-10: no open time outside the room's dates
        if hours:
            minutes = hours[1] - hours[0]
            for c in connection.execute('SELECT * FROM closures WHERE building_id = ? AND date = ?', (room['building_id'], day.isoformat())):
                if c['start_min'] is None:
                    minutes = 0
                    break
                minutes -= max(0, min(c['end_min'], hours[1]) - max(c['start_min'], hours[0]))
            total += max(0, minutes)
        day += timedelta(days=1)
    return total


def _released_minutes(row, tz):
    """Time between start and release counts as booked (RPT-01)."""
    from zoneinfo import ZoneInfo
    released = datetime.fromisoformat(row['released_at']).astimezone(ZoneInfo(tz)).replace(tzinfo=None)
    used = (released - local_dt(row['date'], row['start_min'])).total_seconds() // 60
    return int(max(0, min(used, row['end_min'] - row['start_min'])))


def utilization(connection, date_from, date_to, building_id=None, room_id=None):
    first, last = _range(date_from, date_to)
    rows = []
    for room in _rooms(connection, building_id, room_id):
        open_min = _open_minutes(connection, room, first, last)
        booked = checked = 0
        for b in connection.execute("SELECT * FROM bookings WHERE room_id = ? AND date BETWEEN ? AND ? AND status IN ('active','checked_in','released')",
                                    (room['id'], first.isoformat(), last.isoformat())):
            length = b['end_min'] - b['start_min']
            if b['status'] == 'released':
                booked += _released_minutes(b, room['time_zone'])
            else:
                booked += length
                if b['status'] == 'checked_in':
                    checked += length
        rows.append({'roomId': room['id'], 'roomName': room['name'], 'buildingId': room['building_id'], 'openMinutes': open_min,
                     'bookedMinutes': booked, 'checkedInMinutes': checked,
                     'bookedPercent': _pct(booked, open_min), 'checkedInPercent': _pct(checked, open_min)})
    return {'from': first.isoformat(), 'to': last.isoformat(), 'rows': rows}


def no_shows(connection, date_from, date_to, building_id=None):
    """RPT-02: released / (released + checked in), in rooms that use check-in."""
    first, last = _range(date_from, date_to)
    by_room, by_organizer = {}, {}
    sql = ("SELECT b.status, b.room_id, r.name AS room_name, b.organizer_id, u.display_name FROM bookings b "
           "JOIN rooms r ON r.id = b.room_id JOIN users u ON u.id = b.organizer_id "
           "WHERE r.check_in_required = 1 AND b.status IN ('checked_in','released') AND b.date BETWEEN ? AND ?")
    params = [first.isoformat(), last.isoformat()]
    if building_id:
        sql += ' AND r.building_id = ?'; params.append(building_id)
    for row in connection.execute(sql, params):
        for table, key, name in ((by_room, row['room_id'], row['room_name']), (by_organizer, row['organizer_id'], row['display_name'])):
            entry = table.setdefault(key, {'id': key, 'name': name, 'released': 0, 'checkedIn': 0})
            entry['released' if row['status'] == 'released' else 'checkedIn'] += 1
    finish = lambda table: [e | {'noShowPercent': _pct(e['released'], e['released'] + e['checkedIn'])} for e in sorted(table.values(), key=lambda e: e['id'])]
    return {'from': first.isoformat(), 'to': last.isoformat(), 'rooms': finish(by_room), 'organizers': finish(by_organizer)}


def right_sizing(connection, date_from, date_to, building_id=None):
    """RPT-03: share of bookings using less than half of the room's seats."""
    first, last = _range(date_from, date_to)
    rows = []
    for room in _rooms(connection, building_id, None):
        counts = connection.execute("SELECT COUNT(*) AS total, SUM(CASE WHEN attendee_count * 2 < ? THEN 1 ELSE 0 END) AS small FROM bookings "
                                    "WHERE room_id = ? AND date BETWEEN ? AND ? AND status IN ('active','checked_in','released')",
                                    (room['capacity'], room['id'], first.isoformat(), last.isoformat())).fetchone()
        small = counts['small'] or 0
        rows.append({'roomId': room['id'], 'roomName': room['name'], 'capacity': room['capacity'], 'bookings': counts['total'],
                     'undersizedBookings': small, 'undersizedPercent': _pct(small, counts['total'])})
    return {'from': first.isoformat(), 'to': last.isoformat(), 'rows': rows}


# The header is fixed, so a report without rows still says what it is (E-19). A row with any other field raises ValueError.
CSV_COLUMNS = {
    'utilization': ('roomId', 'roomName', 'buildingId', 'openMinutes', 'bookedMinutes', 'checkedInMinutes', 'bookedPercent', 'checkedInPercent'),
    'no-shows': ('id', 'name', 'released', 'checkedIn', 'noShowPercent', 'kind'),
    'right-sizing': ('roomId', 'roomName', 'capacity', 'bookings', 'undersizedBookings', 'undersizedPercent'),
}


def to_csv(kind, rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS[kind], lineterminator='\n')
    writer.writeheader()
    writer.writerows({k: ('' if v is None else safe_cell(v) if isinstance(v, str) else v) for k, v in r.items()} for r in rows)
    return out.getvalue()
