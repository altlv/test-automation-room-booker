"""The acting user and the permission rules of REQUIREMENTS.md section 2.4 / AUTH-03."""
from dataclasses import dataclass, field

from .errors import forbidden


@dataclass(frozen=True)
class Actor:
    id: str
    username: str
    display_name: str
    role: str
    delegators: frozenset = field(default_factory=frozenset)   # users this actor may act for

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def can_write(self):
        return self.role != 'auditor'

    @property
    def can_read_all(self):
        return self.role in ('admin', 'auditor')

    def acts_for(self, user_id):
        return self.is_admin or user_id == self.id or user_id in self.delegators

    def require_write(self):
        if not self.can_write:
            raise forbidden('Auditors have read-only access')

    def require_admin(self):
        if not self.is_admin:
            raise forbidden('Only facility admins can do this')

    def require_reader(self):
        if not self.can_read_all:
            raise forbidden('Only facility admins and auditors can see this')


SYSTEM = Actor('system', 'system', 'System', 'admin')


def load_actor(connection, user_id):
    row = connection.execute('SELECT * FROM users WHERE id = ? AND active = 1', (user_id,)).fetchone()
    if row is None:
        return None
    delegators = frozenset(r[0] for r in connection.execute(
        'SELECT principal_id FROM delegations WHERE assistant_id = ?', (user_id,)))
    return Actor(row['id'], row['username'], row['display_name'], row['role'], delegators)
