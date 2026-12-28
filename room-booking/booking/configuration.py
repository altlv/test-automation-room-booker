"""Booking rules the facility team can change while the app runs (CONF-01). The values in config.py are the defaults; what
was changed is stored in the database and laid over them, so it survives a restart.

Security limits (sign-in attempts, session length, request rate) and technical switches stay environment settings: they are
the operator's, not the facility team's."""
from . import audit
from .errors import unknown_fields, validation

# name: (attribute of Settings, lowest, highest, step)
RULES = {'maxDurationMinutes': ('max_duration_minutes', 15, 1440, 15), 'horizonDays': ('horizon_days', 1, 365, 1),
         'approvalAbove': ('approval_attendee_threshold', 1, 500, 1), 'quotaActiveBookings': ('quota_active_bookings', 1, 200, 1),
         'quotaDailyMinutes': ('quota_daily_minutes', 15, 1440, 15)}


def rules_json(settings):
    return {name: getattr(settings, attribute) for name, (attribute, *_) in RULES.items()}


class ConfigurationService:
    def __init__(self, store, settings):
        self.store, self.settings = store, settings
        self.defaults = rules_json(settings)

    def load(self):
        """Defaults, with the stored changes on top. Called at start-up and after a fixture reset."""
        with self.store.read() as connection:
            stored = {r['key']: r['value'] for r in connection.execute('SELECT key, value FROM configuration')}
        self._apply(self.defaults | {k: v for k, v in stored.items() if k in RULES})

    def _apply(self, rules):
        for name, value in rules.items():
            setattr(self.settings, RULES[name][0], value)

    def show(self, actor):
        if not actor.is_auditor:
            actor.require('settings')
        return {'rules': rules_json(self.settings), 'defaults': self.defaults,
                'limits': {name: {'min': low, 'max': high, 'step': step} for name, (_, low, high, step) in RULES.items()}}

    def update(self, actor, payload):
        """Change some rules; null puts one back to its default. Bookings already made are not touched."""
        actor.require('settings')
        unknown = set(payload) - set(RULES)
        if unknown:
            raise unknown_fields(unknown)
        if not payload:
            raise validation('Give at least one rule to change')
        for name, value in payload.items():
            _, low, high, step = RULES[name]
            if value is not None and (type(value) is not int or not low <= value <= high or value % step):
                raise validation(f'{name} must be a whole number from {low} to {high}' + (f' in steps of {step}' if step > 1 else ''), name)
        with self.store.write() as connection:
            before = rules_json(self.settings)
            after = before | {k: self.defaults[k] if v is None else v for k, v in payload.items()}
            if after['quotaDailyMinutes'] < after['maxDurationMinutes']:
                raise validation('quotaDailyMinutes must be at least maxDurationMinutes, or nobody could make the longest booking', 'quotaDailyMinutes')
            for name, value in payload.items():
                if value is None:
                    connection.execute('DELETE FROM configuration WHERE key = ?', (name,))
                else:
                    connection.execute('INSERT INTO configuration VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value', (name, value))
            if after != before:
                audit.record(connection, self.settings, actor, 'CONFIGURATION_CHANGED', 'configuration', 'rules', before, after)
        self._apply(after)                    # only once it is stored
        return self.show(actor)
