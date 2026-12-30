"""The acting user and the permission rules of REQUIREMENTS.md section 2.4 / AUTH-03, AUTH-08."""
from dataclasses import dataclass, field
import hashlib
import json

from .errors import forbidden

# AUTH-08: what a facility admin can let someone else do. Accounts and permissions themselves are not on the list, so
# nobody but an admin can hand out rights, and nobody can give themselves more.
PERMISSIONS = {'floors': 'manage floors', 'rooms': 'manage rooms and maintenance', 'closures': 'manage closures', 'waitlist': "manage everyone's waitlist entries",
               'bookings': "see and manage everyone's bookings", 'approvals': 'approve bookings', 'support': 'answer support requests',
               'reports': 'see reports', 'audit': 'see the audit log', 'settings': 'change the configuration'}
OF_ROLE = {'admin': frozenset(PERMISSIONS), 'auditor': frozenset({'reports', 'audit'})}


def permissions_of(row):
    """What a user may manage: what the role brings, plus what an admin granted. An auditor only ever reads."""
    return OF_ROLE.get(row['role']) or frozenset(json.loads(row['permissions']))


def access_mark(role, permissions, delegators):
    """AUTH-10: a short mark of what somebody may do now. It goes with every answer (X-Access), so an open page notices a
    change. It says nothing by itself, and nothing is decided by it: the server checks the rights on every request."""
    return hashlib.sha256(json.dumps([role, sorted(permissions), sorted(delegators)]).encode()).hexdigest()[:12]


def holders(connection, permission):
    """The active people with a permission: who is told when something waits for them (NOTIF-01, SUP-06)."""
    return [r['id'] for r in connection.execute('SELECT * FROM users WHERE active = 1 ORDER BY id') if permission in permissions_of(r)]


@dataclass(frozen=True)
class Actor:
    id: str
    username: str
    display_name: str
    role: str
    delegators: frozenset = field(default_factory=frozenset)   # users this actor may act for
    permissions: frozenset = frozenset()
    via: str | None = None            # how they signed in: 'session', or the ID of the API token (AUD-01)

    @property
    def access(self):
        return access_mark(self.role, self.permissions, self.delegators)

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def can_write(self):
        return not self.is_auditor

    @property
    def is_auditor(self):
        return self.role == 'auditor'

    @property
    def can_read_all(self):
        """Everyone's bookings, private titles included."""
        return self.is_auditor or self.may('bookings')

    def may(self, permission):
        return permission in self.permissions

    def acts_for(self, user_id):
        return self.may('bookings') or user_id == self.id or user_id in self.delegators

    def require_write(self):
        if not self.can_write:
            raise forbidden('Auditors have read-only access')

    def require_admin(self):
        if not self.is_admin:
            raise forbidden('Only facility admins can do this')

    def require(self, permission):
        if not self.may(permission):
            raise forbidden(f'You need the permission to {PERMISSIONS[permission]}')


SYSTEM = Actor('system', 'system', 'System', 'admin', permissions=OF_ROLE['admin'], via='system')


def load_actor(connection, user_id, via=None):
    row = connection.execute('SELECT * FROM users WHERE id = ? AND active = 1', (user_id,)).fetchone()
    if row is None:
        return None
    delegators = frozenset(r[0] for r in connection.execute(
        'SELECT principal_id FROM delegations WHERE assistant_id = ?', (user_id,))) if row['role'] == 'assistant' else frozenset()
    return Actor(row['id'], row['username'], row['display_name'], row['role'], delegators, permissions_of(row), via)
