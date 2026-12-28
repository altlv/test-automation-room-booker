"""Floors of a building (ROOM-09): a whole number, which is the floor's ID within its building, and a name.

Removing a floor keeps its row (soft delete), so audit entries and old rooms still make sense, and it can be restored."""
from . import audit
from .errors import conflict, not_found, unknown_fields, validation
from .rooms import building_row

NAME_MAX = 40
LOWEST, HIGHEST = -5, 100
FLOOR_SQL = ('SELECT f.*, b.name AS building_name, '
             '(SELECT COUNT(*) FROM rooms r WHERE r.building_id = f.building_id AND r.floor = f.id) AS room_count '
             'FROM floors f JOIN buildings b ON b.id = f.building_id')


def floor_json(row):
    return {'buildingId': row['building_id'], 'buildingName': row['building_name'], 'id': row['id'], 'name': row['name'],
            'active': bool(row['active']), 'roomCount': row['room_count']}


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > NAME_MAX:
        raise validation(f'name is required, at most {NAME_MAX} characters', 'name')
    return value.strip()


def _row(connection, building_id, floor_id):
    # Out-of-range numbers never reach SQLite, which cannot store more than 64 bits.
    row = connection.execute(FLOOR_SQL + ' WHERE f.building_id = ? AND f.id = ?', (building_id, floor_id)).fetchone() \
        if LOWEST <= floor_id <= HIGHEST else None
    if row is None:
        raise not_found('FLOOR_NOT_FOUND', 'Floor not found')
    return row


class FloorService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    def list(self, actor, building_id=None, include_removed=False):
        if include_removed and not actor.is_auditor and not actor.may('rooms'):
            actor.require('floors')
        with self.store.read() as connection:
            if building_id:
                building_row(connection, building_id)
            rows = connection.execute(FLOOR_SQL + ' ORDER BY b.name, f.id').fetchall()
            return {'floors': [floor_json(r) for r in rows if (include_removed or r['active'])
                               and (not building_id or r['building_id'] == building_id)]}

    def create(self, actor, building_id, payload):
        actor.require('floors')
        unknown = set(payload) - {'id', 'name'}
        if unknown:
            raise unknown_fields(unknown)
        floor_id = payload.get('id')
        if type(floor_id) is not int or not LOWEST <= floor_id <= HIGHEST:
            raise validation(f'id must be a whole number from {LOWEST} to {HIGHEST}', 'id')
        name = _name(payload.get('name'))
        with self.store.write() as connection:
            building_row(connection, building_id)
            existing = connection.execute('SELECT active FROM floors WHERE building_id = ? AND id = ?', (building_id, floor_id)).fetchone()
            if existing:
                raise conflict('FLOOR_EXISTS', 'This building already has a floor with this number' if existing['active']
                               else 'This building had a floor with this number; restore it instead')
            connection.execute('INSERT INTO floors VALUES (?,?,?,1)', (building_id, floor_id, name))
            floor = floor_json(_row(connection, building_id, floor_id))
            audit.record(connection, self.settings, actor, 'FLOOR_CREATED', 'floor', f'{building_id}/{floor_id}', None, floor)
            return floor

    def update(self, actor, building_id, floor_id, payload):
        """Rename a floor, or remove (active: false) and restore (active: true) it."""
        actor.require('floors')
        unknown = set(payload) - {'name', 'active'}
        if unknown:
            raise unknown_fields(unknown)
        if not payload:
            raise validation('Give at least one field to change')
        if 'active' in payload and not isinstance(payload['active'], bool):
            raise validation('active must be true or false', 'active')
        with self.store.write() as connection:
            row = _row(connection, building_id, floor_id)
            before = floor_json(row)
            name = _name(payload['name']) if 'name' in payload else row['name']
            active = payload.get('active', bool(row['active']))
            if not active and row['active']:
                rooms = connection.execute('SELECT id, name FROM rooms WHERE building_id = ? AND floor = ? ORDER BY name',
                                           (building_id, floor_id)).fetchall()
                if rooms:
                    raise conflict('FLOOR_IN_USE', f"Move these rooms to another floor first: {', '.join(r['name'] for r in rooms)}",
                                   [{'roomId': r['id'], 'roomName': r['name']} for r in rooms])
            connection.execute('UPDATE floors SET name = ?, active = ? WHERE building_id = ? AND id = ?', (name, int(active), building_id, floor_id))
            after = floor_json(_row(connection, building_id, floor_id))
            if after != before:
                action = 'FLOOR_UPDATED' if after['active'] == before['active'] else 'FLOOR_RESTORED' if active else 'FLOOR_REMOVED'
                audit.record(connection, self.settings, actor, action, 'floor', f'{building_id}/{floor_id}', before, after)
            return after
