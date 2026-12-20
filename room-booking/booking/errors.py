"""One error type for every rejected request, rendered as {"error": {"code", "message", "details?"}}."""
import re


class AppError(Exception):
    def __init__(self, status, code, message, details=None, headers=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details, self.headers = status, code, message, details, headers

    def body(self):
        error = {'code': self.code, 'message': self.message}
        if self.details:
            error['details'] = self.details
        return {'error': error}


def validation(message, field=None):
    return AppError(400, 'VALIDATION_ERROR', message, [{'field': field, 'message': message}] if field else None)


def not_found(code, message):
    return AppError(404, code, message)


def conflict(code, message, details=None):
    return AppError(409, code, message, details)


def rule(code, message, details=None):
    return AppError(422, code, message, details)


def forbidden(message='You are not allowed to do this'):
    return AppError(403, 'FORBIDDEN', message)


def transition(current, target):
    return AppError(409, 'INVALID_STATUS_TRANSITION', f'A {current} booking cannot become {target}',
                    [{'from': current, 'to': target}])


FIELD_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,63}')


def unknown_fields(names):
    """API-08 and API-10: one code for unknown fields, fixed text, and only names that look like field names in details."""
    safe = [n for n in sorted(names) if isinstance(n, str) and FIELD_NAME.fullmatch(n)]
    return AppError(400, 'UNKNOWN_FIELD', 'The request has a field this endpoint does not accept',
                    [{'field': n} for n in safe] or None)
