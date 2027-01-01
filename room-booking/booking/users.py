"""Accounts, sign-in, sessions, API tokens and delegation (AUTH-01..06)."""
from datetime import datetime, timedelta
import json
import re

from . import audit
from .bookings import system_cancel
from .db import new_id
from .errors import AppError, conflict, not_found, unknown_fields, validation
from .model import OF_ROLE, PERMISSIONS, SYSTEM, load_actor, permissions_of
from .notifications import notify
from .paging import page
from .rooms import ROLES
from .security import DUMMY_HASH, digest, hash_password, token, verify_password
from .timeutil import iso_utc, local_dt
from .waitlist import close_for_user

USERNAME = re.compile(r'^[a-z][a-z0-9._-]{1,30}$')


def user_json(row, delegates, delegators):
    return {'id': row['id'], 'username': row['username'], 'displayName': row['display_name'], 'role': row['role'],
            'active': bool(row['active']), 'createdAt': row['created_at'], 'deactivatedAt': row['deactivated_at'],
            'delegates': delegates, 'delegators': delegators, 'permissions': [p for p in PERMISSIONS if p in permissions_of(row)]}


def directory_json(row):
    return {'id': row['id'], 'username': row['username'], 'displayName': row['display_name']}


def check_password(value, field='password'):
    if not isinstance(value, str) or len(value) < 10 or len(value) > 128:
        raise validation(f'{field} must be 10 to 128 characters', field)
    return value


class UserService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    # ---------- sign-in (AUTH-01, AUTH-04) ----------
    def login(self, username, password):
        if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
            raise validation('username and password are required')
        name = username.strip().lower()
        now = self.settings.clock.now()
        window_start = iso_utc(now - timedelta(minutes=self.settings.lockout_minutes))
        with self.store.write() as connection:
            failures = connection.execute('SELECT COUNT(*) FROM login_failures WHERE username = ? AND at > ?', (name, window_start)).fetchone()[0]
            if failures >= self.settings.lockout_attempts:
                newest = connection.execute('SELECT MAX(at) FROM login_failures WHERE username = ?', (name,)).fetchone()[0]
                unlock = datetime.fromisoformat(newest) + timedelta(minutes=self.settings.lockout_minutes)
                raise AppError(423, 'ACCOUNT_LOCKED', 'Too many failed sign-ins. Try again later.',
                               [{'retryAfterSeconds': max(60, int((unlock - now).total_seconds()))}])
            row = connection.execute('SELECT * FROM users WHERE username = ?', (name,)).fetchone()
            valid = verify_password(password, row['password_hash'] if row else DUMMY_HASH) and row is not None and row['active']
            if not valid:
                connection.execute('INSERT INTO login_failures VALUES (?, ?)', (name, iso_utc(now)))
                audit.record(connection, self.settings, 'anonymous', 'LOGIN_FAILED', 'user', name)
                # Commit the failure even though the request is rejected.
                connection.execute('COMMIT')
                connection.execute('BEGIN IMMEDIATE')
                raise AppError(401, 'INVALID_CREDENTIALS', 'Username or password is wrong')
            connection.execute('DELETE FROM login_failures WHERE username = ?', (name,))
            connection.execute('UPDATE users SET last_sign_in = ? WHERE id = ?', (iso_utc(now), row['id']))          # AUTH-09
            return self._new_session(connection, row['id'], 'LOGIN')

    def _new_session(self, connection, user_id, action):
        raw = token('rbs_')
        csrf = token('csrf_')
        now = iso_utc(self.settings.clock.now())
        connection.execute('INSERT INTO auth_sessions VALUES (?,?,?,?,?)', (digest(raw), user_id, csrf, now, now))
        audit.record(connection, self.settings, user_id, action, 'user', user_id)
        return {'session': raw, 'csrfToken': csrf, 'user': self.me_in(connection, user_id)}

    def session_for_test(self, username):
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM users WHERE username = ? AND active = 1', (username,)).fetchone()
            if row is None:
                raise not_found('USER_NOT_FOUND', 'No active user with that username')
            result = self._new_session(connection, row['id'], 'TEST_SESSION')
            api_token = token('rbt_')
            connection.execute('INSERT INTO api_tokens VALUES (?,?,?,?,?,NULL,NULL)',
                               (new_id(connection, 'TK', self.settings), row['id'], 'test session', digest(api_token), iso_utc(self.settings.clock.now())))
            return result | {'apiToken': api_token}

    def logout(self, raw_session):
        if raw_session:
            with self.store.write() as connection:
                connection.execute('DELETE FROM auth_sessions WHERE id = ?', (digest(raw_session),))

    def authenticate(self, raw_session=None, bearer=None):
        """(actor, csrf or None, via) for a session cookie or API token; (None, None, None) when neither is valid."""
        now = self.settings.clock.now()
        with self.store.write() as connection:
            if bearer:
                row = connection.execute('SELECT * FROM api_tokens WHERE hash = ? AND revoked_at IS NULL', (digest(bearer),)).fetchone()
                if row is not None:
                    actor = load_actor(connection, row['user_id'], via=row['id'])
                    if actor:
                        connection.execute('UPDATE api_tokens SET last_used_at = ? WHERE id = ?', (iso_utc(now), row['id']))
                        return actor, None, 'token'
                return None, None, None
            if raw_session:
                row = connection.execute('SELECT * FROM auth_sessions WHERE id = ?', (digest(raw_session),)).fetchone()
                if row is None:
                    return None, None, None
                if datetime.fromisoformat(row['last_seen']) + timedelta(hours=self.settings.session_idle_hours) < now:
                    connection.execute('DELETE FROM auth_sessions WHERE id = ?', (row['id'],))
                    return None, None, None
                actor = load_actor(connection, row['user_id'], via='session')
                if actor is None:
                    return None, None, None
                connection.execute('UPDATE auth_sessions SET last_seen = ? WHERE id = ?', (iso_utc(now), row['id']))
                return actor, row['csrf'], 'session'
        return None, None, None

    def me_in(self, connection, user_id):
        row = connection.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
        delegates = [directory_json(r) for r in connection.execute(
            'SELECT u.* FROM delegations d JOIN users u ON u.id = d.assistant_id WHERE d.principal_id = ? ORDER BY u.username', (user_id,))]
        delegators = [directory_json(r) for r in connection.execute(
            "SELECT u.* FROM delegations d JOIN users u ON u.id = d.principal_id JOIN users a ON a.id = d.assistant_id AND a.role = 'assistant' "
            'WHERE d.assistant_id = ? AND u.active = 1 ORDER BY u.username',
            (user_id,))]
        return user_json(row, delegates, delegators)

    def _account(self, connection, user_id):
        """AUTH-09: what an admin needs to look after an account, besides what the person sees themself."""
        row = connection.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
        now = self.settings.clock.now()
        since = iso_utc(now - timedelta(minutes=self.settings.lockout_minutes))
        failed = [r['at'] for r in connection.execute('SELECT at FROM login_failures WHERE username = ? AND at > ? ORDER BY at', (row['username'], since))]
        locked = iso_utc(datetime.fromisoformat(failed[-1]) + timedelta(minutes=self.settings.lockout_minutes)) if len(failed) >= self.settings.lockout_attempts else None
        return self.me_in(connection, user_id) | {'lastSignInAt': row['last_sign_in'], 'lockedUntil': locked}

    def me(self, actor):
        with self.store.read() as connection:
            return self.me_in(connection, actor.id)

    def change_password(self, actor, current, new, keep_session=None):
        check_password(new, 'newPassword')
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM users WHERE id = ?', (actor.id,)).fetchone()
            if not isinstance(current, str) or not verify_password(current, row['password_hash']):
                raise AppError(401, 'INVALID_CREDENTIALS', 'The current password is wrong')
            connection.execute('UPDATE users SET password_hash = ? WHERE id = ?', (hash_password(new, self.settings.password_iterations), actor.id))
            # Every other session and every API token stops working (SEC-API2).
            connection.execute('DELETE FROM auth_sessions WHERE user_id = ? AND id IS NOT ?', (actor.id, digest(keep_session) if keep_session else None))
            revoked = [r[0] for r in connection.execute('SELECT id FROM api_tokens WHERE user_id = ? AND revoked_at IS NULL ORDER BY id', (actor.id,))]
            connection.execute('UPDATE api_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL', (iso_utc(self.settings.clock.now()), actor.id))
            audit.record(connection, self.settings, actor, 'PASSWORD_CHANGED', 'user', actor.id, None, {'revokedTokens': revoked})
            return {'changed': True, 'otherSessionsEnded': True, 'apiTokensRevoked': True}

    # ---------- API tokens (AUTH-05) ----------
    def create_token(self, actor, name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
            raise validation('name is required, at most 40 characters', 'name')
        with self.store.write() as connection:
            raw = token('rbt_')
            token_id = new_id(connection, 'TK', self.settings)
            connection.execute('INSERT INTO api_tokens VALUES (?,?,?,?,?,NULL,NULL)',
                               (token_id, actor.id, name.strip(), digest(raw), iso_utc(self.settings.clock.now())))
            # AUD-01: who issued which key, for whom, and what it can do. Never the key.
            issued = connection.execute('SELECT * FROM api_tokens WHERE id = ?', (token_id,)).fetchone()
            audit.record(connection, self.settings, actor, 'TOKEN_CREATED', 'api_token', token_id, None, self._token_facts(actor, issued))
            return {'id': token_id, 'name': name.strip(), 'token': raw, 'note': 'Shown once. Only a hash is stored.'}

    @staticmethod
    def _token_facts(owner, row):
        return {'tokenId': row['id'], 'name': row['name'], 'ownerId': owner.id, 'ownerName': owner.display_name, 'role': owner.role,
                'createdAt': row['created_at'], 'lastUsedAt': row['last_used_at'], 'revokedAt': row['revoked_at']}

    def list_tokens(self, actor):
        with self.store.read() as connection:
            return {'tokens': [{'id': r['id'], 'name': r['name'], 'createdAt': r['created_at'], 'lastUsedAt': r['last_used_at'],
                                'revokedAt': r['revoked_at']} for r in connection.execute(
                'SELECT * FROM api_tokens WHERE user_id = ? ORDER BY created_at', (actor.id,))]}

    def revoke_token(self, actor, token_id):
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM api_tokens WHERE id = ? AND user_id = ?', (token_id, actor.id)).fetchone()
            if row is None:
                raise not_found('TOKEN_NOT_FOUND', 'Token not found')
            if row['revoked_at'] is None:
                connection.execute('UPDATE api_tokens SET revoked_at = ? WHERE id = ?', (iso_utc(self.settings.clock.now()), token_id))
                revoked = connection.execute('SELECT * FROM api_tokens WHERE id = ?', (token_id,)).fetchone()
                audit.record(connection, self.settings, actor, 'TOKEN_REVOKED', 'api_token', token_id,
                             self._token_facts(actor, row), self._token_facts(actor, revoked))
            return {'id': token_id, 'revoked': True}

    # ---------- calendar feed (CAL-05) ----------
    def feed_token(self, actor, regenerate=False):
        with self.store.write() as connection:
            row = connection.execute('SELECT feed_token FROM users WHERE id = ?', (actor.id,)).fetchone()
            value = row['feed_token']
            if value is None or regenerate:
                value = token('feed_')
                connection.execute('UPDATE users SET feed_token = ? WHERE id = ?', (value, actor.id))
                audit.record(connection, self.settings, actor, 'FEED_TOKEN_REGENERATED', 'user', actor.id)
            return {'feedUrl': f'/calendar/{value}.ics'}

    # ---------- directory and admin (AUTH-06) ----------
    def directory(self, actor):
        # Only who books or waits for anybody is told who cannot be chosen: it gives away who the auditors are (SEC-API3).
        chooses = actor.may('bookings') or actor.may('waitlist')
        with self.store.read() as connection:
            return {'users': [directory_json(r) | ({'canBook': r['role'] != 'auditor'} if chooses else {}) for r in connection.execute('SELECT * FROM users WHERE active = 1 ORDER BY display_name')]}

    def list_users(self, actor, limit=None, cursor=None):
        actor.require_admin()
        with self.store.read() as connection:
            rows = connection.execute('SELECT * FROM users ORDER BY username').fetchall()
            return page([self._account(connection, r['id']) for r in rows], limit, cursor, 'users')

    def create_user(self, actor, payload):
        actor.require_admin()
        unknown = set(payload) - {'username', 'displayName', 'role', 'password'}
        if unknown:
            raise unknown_fields(unknown)
        username = payload.get('username')
        if not isinstance(username, str) or not USERNAME.fullmatch(username):
            raise validation('username must be 2-31 characters: lower-case letters, digits, dot, dash or underscore, starting with a letter', 'username')
        display = payload.get('displayName')
        if not isinstance(display, str) or not display.strip() or len(display.strip()) > 40:
            raise validation('displayName is required, at most 40 characters', 'displayName')
        role = payload.get('role', 'employee')
        if role not in ROLES:
            raise validation(f"role must be one of: {', '.join(ROLES)}", 'role')
        password = check_password(payload.get('password'))
        with self.store.write() as connection:
            if connection.execute('SELECT 1 FROM users WHERE username = ?', (username,)).fetchone():
                raise conflict('USERNAME_TAKEN', 'This username is taken')
            user_id = new_id(connection, 'U', self.settings)
            connection.execute('INSERT INTO users (id, username, display_name, role, password_hash, created_at) VALUES (?,?,?,?,?,?)',
                               (user_id, username, display.strip(), role, hash_password(password, self.settings.password_iterations),
                                iso_utc(self.settings.clock.now())))
            user = self.me_in(connection, user_id)
            audit.record(connection, self.settings, actor, 'USER_CREATED', 'user', user_id, None, user)
            return user

    def update_user(self, actor, user_id, payload):
        actor.require_admin()
        unknown = set(payload) - {'displayName', 'role', 'password', 'active', 'delegates', 'permissions'}
        if unknown:
            raise unknown_fields(unknown)
        if not payload:
            raise validation('Give at least one field to change')
        with self.store.write() as connection:
            row = connection.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
            if row is None:
                raise not_found('USER_NOT_FOUND', 'User not found')
            before = self.me_in(connection, user_id)
            acted_for = self._pairs(connection)
            cancelled, ended = [], {}
            if 'displayName' in payload:
                display = payload['displayName']
                if not isinstance(display, str) or not display.strip() or len(display.strip()) > 40:
                    raise validation('displayName must be 1 to 40 characters', 'displayName')
                connection.execute('UPDATE users SET display_name = ? WHERE id = ?', (display.strip(), user_id))
            if 'role' in payload:
                if payload['role'] not in ROLES:
                    raise validation(f"role must be one of: {', '.join(ROLES)}", 'role')
                if user_id == actor.id and payload['role'] != 'admin':
                    raise conflict('CANNOT_DEMOTE_SELF', 'You cannot remove your own admin role')
                connection.execute('UPDATE users SET role = ? WHERE id = ?', (payload['role'], user_id))
                if payload['role'] != 'assistant':          # only assistants book for others (AUTH-06); admins may anyway
                    connection.execute('DELETE FROM delegations WHERE assistant_id = ?', (user_id,))
                if payload['role'] == 'auditor':          # and nobody books for an auditor (AUTH-09)
                    connection.execute('DELETE FROM delegations WHERE principal_id = ?', (user_id,))
                    close_for_user(connection, self.settings, actor, row)
                if payload['role'] in OF_ROLE:          # the role says it all; nothing granted earlier may linger
                    connection.execute("UPDATE users SET permissions = '[]' WHERE id = ?", (user_id,))
            if 'permissions' in payload:
                self._grant(connection, user_id, payload['permissions'])
            if 'password' in payload:
                connection.execute('UPDATE users SET password_hash = ? WHERE id = ?',
                                   (hash_password(check_password(payload['password']), self.settings.password_iterations), user_id))
                # Whoever knew the old password is out everywhere, API keys included, and a locked account opens again (AUTH-09).
                connection.execute('DELETE FROM auth_sessions WHERE user_id = ?', (user_id,))
                connection.execute('DELETE FROM login_failures WHERE username = ?', (row['username'],))
                ended['revokedTokens'] = self._revoke_all(connection, user_id)
                if user_id != actor.id:
                    notify(connection, self.settings, [user_id], 'PASSWORD_RESET', None, 'Your password was reset',
                           f'{actor.display_name} gave you a new password. Your API keys no longer work; create new ones in Settings.')
            if 'delegates' in payload:
                delegates = payload['delegates']
                if not isinstance(delegates, list) or any(not isinstance(d, str) or d == user_id for d in delegates):
                    raise validation('delegates must be a list of other users\' IDs', 'delegates')
                if delegates and payload.get('role', row['role']) == 'auditor':
                    raise validation('Nobody can book for an auditor, who has no bookings', 'delegates')
                for d in delegates:
                    if connection.execute("SELECT 1 FROM users WHERE id = ? AND active = 1 AND role = 'assistant'", (d,)).fetchone() is None:
                        raise validation('A delegate does not exist, is inactive or does not have the role assistant', 'delegates')
                connection.execute('DELETE FROM delegations WHERE principal_id = ?', (user_id,))
                connection.executemany('INSERT INTO delegations VALUES (?, ?)', [(user_id, d) for d in dict.fromkeys(delegates)])
            if 'active' in payload:
                if not isinstance(payload['active'], bool):
                    raise validation('active must be true or false', 'active')
                if user_id == actor.id and not payload['active']:
                    raise conflict('CANNOT_DEACTIVATE_SELF', 'You cannot deactivate your own account')
                if row['active'] and not payload['active']:
                    cancelled, left = self._deactivate(connection, actor, row)
                    ended = left | {'revokedTokens': sorted({*left['revokedTokens'], *ended.get('revokedTokens', [])})}
                elif not row['active'] and payload['active']:
                    connection.execute('UPDATE users SET active = 1, deactivated_at = NULL WHERE id = ?', (user_id,))
            if connection.execute("SELECT 1 FROM users WHERE role = 'admin' AND active = 1").fetchone() is None:
                # Nobody can remove themself, but two admins could remove each other at the same moment.
                raise conflict('LAST_ADMIN', 'This is the last facility admin; make someone else an admin first')
            after = self.me_in(connection, user_id)
            self._tell_delegation(connection, actor, acted_for)
            if after['permissions'] != before['permissions'] and user_id != actor.id:
                now_may = ', '.join(PERMISSIONS[p] for p in after['permissions']) or 'nothing beyond your own bookings'
                notify(connection, self.settings, [user_id], 'PERMISSIONS_CHANGED', None, 'What you may manage was changed',
                       f'{actor.display_name} changed what you may manage. You may now: {now_may}.')
            audit.record(connection, self.settings, actor, 'USER_UPDATED', 'user', user_id, before,
                         after | {'cancelledBookings': cancelled, 'passwordReset': 'password' in payload} | ended)
            return self._account(connection, user_id) | {'cancelledBookings': cancelled}

    @staticmethod
    def _pairs(connection):
        return {(r['principal_id'], r['assistant_id']) for r in connection.execute('SELECT principal_id, assistant_id FROM delegations')}

    def _tell_delegation(self, connection, actor, before):
        """AUTH-06: a person hears who may act for them from now on, or no longer; the assistant hears it too."""
        now, names = self._pairs(connection), {r['id']: r['display_name'] for r in connection.execute('SELECT id, display_name FROM users')}
        for pairs, may, read in ((now - before, 'may now', ', and read your private bookings'), (before - now, 'may no longer', '')):
            for person in sorted({p for p, _ in pairs}):
                who = ', '.join(sorted(names[a] for p, a in pairs if p == person))
                notify(connection, self.settings, [person], 'DELEGATION_CHANGED', None, 'Who may act for you was changed',
                       f'{actor.display_name} changed who may act for you. {who} {may} book, change and cancel for you{read}.')
            for person, assistant in sorted(pairs):
                notify(connection, self.settings, [assistant], 'DELEGATION_CHANGED', None, 'Whom you may act for was changed',
                       f'{actor.display_name} changed whom you may act for. You {may} book, change and cancel for {names[person]}.')

    @staticmethod
    def _grant(connection, user_id, wanted):
        """AUTH-08: replace what an employee or assistant was granted."""
        if not isinstance(wanted, list) or any(not isinstance(p, str) or p not in PERMISSIONS for p in wanted):
            raise validation(f"permissions must be a list drawn from: {', '.join(PERMISSIONS)}", 'permissions')
        role = connection.execute('SELECT role FROM users WHERE id = ?', (user_id,)).fetchone()['role']
        if role in OF_ROLE and wanted:
            raise validation('Only employees and assistants can be given permissions: a facility admin has them all, an auditor only reads', 'permissions')
        connection.execute('UPDATE users SET permissions = ? WHERE id = ?', (json.dumps([p for p in PERMISSIONS if p in wanted]), user_id))

    def _deactivate(self, connection, actor, row):
        close_for_user(connection, self.settings, actor, row)      # first, so the slots freed below are not offered to this person
        cancelled = []
        for booking in connection.execute("SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id "
                                          "JOIN buildings bl ON bl.id = r.building_id WHERE b.organizer_id = ? "
                                          "AND b.status IN ('pending','active') ORDER BY b.date, b.start_min", (row['id'],)).fetchall():
            if local_dt(booking['date'], booking['start_min']) > self.settings.clock.local(booking['time_zone']):
                system_cancel(connection, self.settings, actor, booking, 'USER_DEACTIVATED', f"{row['display_name']}'s account was deactivated")
                cancelled.append(booking['id'])
        # Deactivate after cancelling, so the organizer still receives the cancellation notices.
        connection.execute('UPDATE users SET active = 0, deactivated_at = ? WHERE id = ?', (iso_utc(self.settings.clock.now()), row['id']))
        connection.execute('DELETE FROM auth_sessions WHERE user_id = ?', (row['id'],))
        return cancelled, self._end_access(connection, actor, row)

    def _revoke_all(self, connection, user_id):
        ids = [r[0] for r in connection.execute('SELECT id FROM api_tokens WHERE user_id = ? AND revoked_at IS NULL ORDER BY id', (user_id,))]
        connection.execute('UPDATE api_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL', (iso_utc(self.settings.clock.now()), user_id))
        return ids

    def _end_access(self, connection, actor, row):
        """AUTH-07: what a deactivated person held ends for good; reactivating the account does not bring it back."""
        from .bookings import load_row, snapshot
        now = iso_utc(self.settings.clock.now())
        revoked = self._revoke_all(connection, row['id'])
        connection.execute("UPDATE users SET feed_token = NULL, permissions = '[]' WHERE id = ?", (row['id'],))
        delegations = [dict(r) for r in connection.execute('SELECT principal_id AS principalId, assistant_id AS assistantId FROM delegations '
                                                           'WHERE principal_id = ? OR assistant_id = ? ORDER BY 1, 2', (row['id'], row['id']))]
        connection.execute('DELETE FROM delegations WHERE principal_id = ? OR assistant_id = ?', (row['id'], row['id']))
        left = []
        for b in connection.execute("SELECT b.*, bl.time_zone FROM bookings b JOIN rooms r ON r.id = b.room_id JOIN buildings bl ON bl.id = r.building_id "
                                    "JOIN booking_attendees a ON a.booking_id = b.id WHERE a.user_id = ? AND b.status IN ('pending','active') "
                                    "ORDER BY b.date, b.start_min", (row['id'],)).fetchall():
            if local_dt(b['date'], b['start_min']) <= self.settings.clock.local(b['time_zone']):
                continue
            before = snapshot(connection, b)
            connection.execute('DELETE FROM booking_attendees WHERE booking_id = ? AND user_id = ?', (b['id'], row['id']))
            connection.execute('UPDATE bookings SET version = version + 1, updated_at = ? WHERE id = ?', (now, b['id']))
            audit.record(connection, self.settings, actor, 'BOOKING_UPDATED', 'booking', b['id'], before, snapshot(connection, load_row(connection, b['id'])))
            notify(connection, self.settings, [b['organizer_id']], 'BOOKING_CHANGED', b['id'], f"Changed: {b['title']}",
                   f"{row['display_name']} is no longer invited to {b['title']} on {b['date']}, because their account was deactivated. "
                   'The number of people was not changed.')
            left.append(b['id'])
        return {'revokedTokens': revoked, 'endedDelegations': delegations, 'leftBookings': left}


def purge_expired_sessions(connection, settings):
    limit = iso_utc(settings.clock.now() - timedelta(hours=settings.session_idle_hours))
    ids = [r[0] for r in connection.execute('SELECT id FROM auth_sessions WHERE last_seen < ?', (limit,))]
    connection.execute('DELETE FROM auth_sessions WHERE last_seen < ?', (limit,))
    return [f'session-{i[:8]}' for i in ids]


__all__ = ['UserService', 'SYSTEM', 'purge_expired_sessions']
