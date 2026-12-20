"""Cursor pagination for list endpoints (API-04). The cursor is opaque to clients."""
import base64

from .errors import validation

DEFAULT_LIMIT, MAX_LIMIT = 50, 200


def _decode(cursor):
    try:
        value = int(base64.urlsafe_b64decode(cursor.encode()).decode().removeprefix('o:'))
        if value < 0:
            raise ValueError
        return value
    except (ValueError, UnicodeDecodeError):
        raise validation('cursor is not valid; pass the nextCursor of a previous response', 'cursor') from None


def page(items, limit, cursor, key):
    limit = DEFAULT_LIMIT if limit is None else limit
    if not 1 <= limit <= MAX_LIMIT:
        raise validation(f'limit must be between 1 and {MAX_LIMIT}', 'limit')
    offset = _decode(cursor) if cursor else 0
    chunk = items[offset:offset + limit]
    more = offset + limit < len(items)
    return {key: chunk, 'nextCursor': base64.urlsafe_b64encode(f'o:{offset + limit}'.encode()).decode() if more else None,
            'total': len(items)}
