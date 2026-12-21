"""Password hashing (NFR-05) and random secrets."""
import base64
import hashlib
import hmac
import secrets


def hash_password(password, iterations=600_000):
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), iterations)
    return f'pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode()}'


def verify_password(password, stored):
    try:
        algorithm, iterations, salt, expected = stored.split('$')
    except (AttributeError, ValueError):
        return False
    if algorithm != 'pbkdf2_sha256':
        return False
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(base64.b64encode(digest).decode(), expected)


# A real-format hash used to spend equal time on unknown usernames (no user enumeration by timing).
DUMMY_HASH = 'pbkdf2_sha256$600000$0000000000000000$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='


def token(prefix):
    return prefix + secrets.token_urlsafe(24)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()
