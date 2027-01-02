"""HTTP layer. Every rejection is a 4xx/5xx with {"error": {"code", "message", "details?", "requestId"}} (API-01, API-05)."""
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
import logging
import re
import sys
import threading
import time
from typing import Any
import uuid

from fastapi import APIRouter, Body, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import audit as audit_log
from . import contract, jobs, notifications, reports
from .bookings import BookingService, load_row, readable, waiting_for
from .calendar_export import booking_ics, feed_ics
from .closures import ClosureService
from .floors import FloorService
from .config import BASE, load_settings, parse_instant
from .configuration import ConfigurationService, rules_json
from .db import SCHEMA_VERSION, Store
from .matching import MAX_LENGTH
from .errors import AppError, validation
from .model import Actor, access_mark
from .rooms import RoomService
from .series import SeriesService
from .users import UserService
from .support import SupportService
from .waitlist import WaitlistService
from .workshops import WorkshopService

STATIC = BASE / 'static'
COOKIE = 'rb_session'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
DOCS_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' "
            "https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; frame-ancestors 'none'; base-uri 'none'")
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)
OBJECT = Body(..., examples=[{}])

log = logging.getLogger('room_booking.http')


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = defaultdict(int)
        self.latency = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
        self.latency_sum = defaultdict(float)

    def observe(self, method, route, status, seconds):
        with self.lock:
            self.requests[(method, route, status)] += 1
            buckets = self.latency[(method, route)]
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    buckets[i] += 1
            buckets[-1] += 1
            self.latency_sum[(method, route)] += seconds

    def render(self):
        lines = ['# HELP http_requests_total HTTP requests by method, route and status.', '# TYPE http_requests_total counter']
        with self.lock:
            for (method, route, status), count in sorted(self.requests.items()):
                lines.append(f'http_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}')
            lines += ['# HELP http_request_duration_seconds Request latency.', '# TYPE http_request_duration_seconds histogram']
            for (method, route), buckets in sorted(self.latency.items()):
                labels = f'method="{method}",route="{route}"'
                for bound, count in zip(BUCKETS, buckets):
                    lines.append(f'http_request_duration_seconds_bucket{{{labels},le="{bound}"}} {count}')
                lines.append(f'http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {buckets[-1]}')
                lines.append(f'http_request_duration_seconds_sum{{{labels}}} {self.latency_sum[(method, route)]:.6f}')
                lines.append(f'http_request_duration_seconds_count{{{labels}}} {buckets[-1]}')
        return '\n'.join(lines) + '\n'


class RateLimiter:
    """API-06: requests per minute per user, in a sliding window of real time."""

    def __init__(self, limit):
        self.limit, self.lock, self.hits = limit, threading.Lock(), defaultdict(deque)

    def check(self, key):
        now = time.monotonic()
        with self.lock:
            hits = self.hits[key]
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= self.limit:
                retry = int(60 - (now - hits[0])) + 1
                raise AppError(429, 'RATE_LIMITED', f'More than {self.limit} requests in a minute; slow down', headers={'Retry-After': str(retry)})
            hits.append(now)


def _json_logger():
    logger = logging.getLogger('room_booking')
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter('%(message)s'))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def _safe_path(path):
    return '/calendar/***.ics' if path.startswith('/calendar/') else path


FIELD_PATH = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,63}(\.[A-Za-z0-9_]{1,64}){0,5}')


def safe_field(path):
    return path if path and FIELD_PATH.fullmatch(path) else None


def create_app(settings=None):
    settings = settings or load_settings()
    if settings.enable_test_api and not settings.is_loopback:                                     # TEST-07
        raise RuntimeError('ENABLE_TEST_API=1 is only allowed when HOST is a loopback address')
    store = Store(settings)
    rooms = RoomService(store, settings)
    bookings = BookingService(store, settings)
    series = SeriesService(store, settings, bookings)
    waitlist = WaitlistService(store, settings, bookings)
    support = SupportService(store, settings)
    closures = ClosureService(store, settings)
    floors = FloorService(store, settings)
    users = UserService(store, settings)
    workshops = WorkshopService(store, settings.clock)
    configuration = ConfigurationService(store, settings)
    if store.exists():
        configuration.load()
    metrics = Metrics()
    limiter = RateLimiter(settings.rate_limit_per_minute)
    scheduler = jobs.Scheduler(store, settings)
    if settings.log_requests:
        _json_logger()

    @asynccontextmanager
    async def lifespan(_app):
        if settings.run_scheduler:
            scheduler.start()
        yield
        scheduler.stop()

    app = FastAPI(lifespan=lifespan, title='Room Booking demo', version='3.0.0',
                  description='Meeting-room booking for a three-building office, plus the ATD 2026 Session Seat Desk API. '
                              'Fictional fixture data only; built as a system under test. Sign in with POST /api/v1/auth/login '
                              '(cookie + X-CSRF-Token) or send "Authorization: Bearer <token>".')
    app.state.settings, app.state.store, app.state.metrics, app.state.scheduler = settings, store, metrics, scheduler

    # ---------- middleware: request id, metrics, logs, security headers ----------
    def refuse(request, status, code, message):
        return JSONResponse({'error': {'code': code, 'message': message, 'requestId': getattr(request.state, 'request_id', None)}},
                            status_code=status)

    @app.middleware('http')
    async def guard(request: Request, call_next):
        # DNS rebinding (SEC-API8): only our own host names are served. Body size cap (SEC-API4).
        host = request.headers.get('host', '').rsplit(':', 1)[0] if not request.headers.get('host', '').startswith('[') \
            else request.headers.get('host', '').split(']')[0] + ']'
        if host.lower() not in settings.allowed_hosts:
            return refuse(request, 403, 'HOST_FORBIDDEN', 'Unrecognised Host header')
        length = request.headers.get('content-length')
        if length is not None and (not length.isascii() or not length.isdigit() or int(length) > settings.max_body_bytes):
            return refuse(request, 413, 'BODY_TOO_LARGE', f'Request body exceeds {settings.max_body_bytes} bytes')
        if request.method in ('POST', 'PUT', 'PATCH') and 'chunked' in request.headers.get('transfer-encoding', '').lower():
            return refuse(request, 411, 'LENGTH_REQUIRED', 'Send a Content-Length; chunked bodies are not accepted')
        return await call_next(request)

    @app.middleware('http')
    async def envelope(request: Request, call_next):
        request_id = request.headers.get('X-Request-Id', '')
        if not (0 < len(request_id) <= 64 and all(c.isalnum() or c in '-_.' for c in request_id)):
            request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        audit_log.REQUEST_ID.set(request_id)                                                       # AUD-01
        request.state.actor_id = request.state.access = None
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - started
        route = request.scope.get('route')
        metrics.observe(request.method, getattr(route, 'path', 'unmatched'), response.status_code, elapsed)
        response.headers['X-Request-Id'] = request_id
        if request.state.access:
            response.headers['X-Access'] = request.state.access                                    # AUTH-10
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = DOCS_CSP if request.url.path in ('/docs', '/redoc') else CSP
        if request.url.path.startswith(('/api/', '/auth', '/me')):
            response.headers.setdefault('Cache-Control', 'no-store')
        elif request.url.path == '/' or request.url.path.startswith('/static/'):
            # NFR-18 (finding E-08): revalidate the page and its scripts on every load (cheap with the ETag), so after an
            # update nobody runs old pages against the new API.
            response.headers.setdefault('Cache-Control', 'no-cache')
        if settings.log_requests:
            log.info(json.dumps({'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'level': 'info', 'requestId': request_id,
                                 'userId': request.state.actor_id, 'method': request.method, 'path': _safe_path(request.url.path),
                                 'status': response.status_code, 'durationMs': round(elapsed * 1000, 1)}))
        return response

    def error_json(request, exc: AppError):
        body = exc.body()
        body['error']['requestId'] = getattr(request.state, 'request_id', None)
        return JSONResponse(body, status_code=exc.status, headers=exc.headers)

    @app.exception_handler(AppError)
    async def app_error(request, exc):
        return error_json(request, exc)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        errors = exc.errors()
        if any(e.get('type') == 'json_invalid' for e in errors):
            return error_json(request, AppError(400, 'MALFORMED_JSON', 'Request body is not valid JSON'))
        # A field path is reported only when it looks like one: keys of a caller's object are caller input (SEC-API8).
        details = [{'field': safe_field('.'.join(str(p) for p in e.get('loc', ())[1:])), 'message': e.get('msg')} for e in errors]
        first = details[0]
        message = f"{first['field']}: {first['message']}" if first['field'] else first['message']
        return error_json(request, AppError(400, 'VALIDATION_ERROR', message, details))

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        # Full detail to the server log only; the client gets no stack trace (SEC-API8).
        log.exception('unhandled error, request %s', getattr(request.state, 'request_id', None))
        return error_json(request, AppError(500, 'INTERNAL_ERROR', 'Internal error. The request was not completed.'))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        code = {404: 'NOT_FOUND', 405: 'METHOD_NOT_ALLOWED'}.get(exc.status_code, 'HTTP_ERROR')
        return error_json(request, AppError(exc.status_code, code, str(exc.detail)))

    # ---------- authentication (AUTH-02) ----------
    def authenticate(request: Request, required=True):
        auth = request.headers.get('Authorization', '')
        bearer = auth[7:].strip() if auth.lower().startswith('bearer ') else None
        actor, csrf, via = users.authenticate(request.cookies.get(COOKIE), bearer)
        if actor is None:
            if required:
                raise AppError(401, 'UNAUTHENTICATED', 'Sign in first, or send an API token')
            return None
        if via == 'session' and request.method not in SAFE_METHODS and request.headers.get('X-CSRF-Token') != csrf:   # NFR-05
            raise AppError(403, 'CSRF_TOKEN_INVALID', 'Missing or wrong X-CSRF-Token header')
        request.state.actor_id, request.state.access = actor.id, actor.access
        if not settings.enable_test_api:
            limiter.check(actor.id)
        return actor

    def current(request: Request) -> Actor:
        return authenticate(request)

    def workshop_guard(request: Request):
        if not settings.workshop_open_api:                                                        # WS-03
            authenticate(request)

    def as_dict(body, name='body'):
        if not isinstance(body, dict):
            raise validation(f'The {name} must be a JSON object')
        return body

    def csv_response(text, name):
        return PlainTextResponse(text, media_type='text/csv; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{name}"'})

    # ---------- UI ----------
    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(STATIC / 'index.html')

    app.mount('/static', StaticFiles(directory=STATIC), name='static')

    api = APIRouter()

    # ---------- meta ----------
    @api.get('/health', tags=['meta'], summary='Liveness, including a database check')
    def health():
        try:
            store.check()
        except AppError:
            return JSONResponse({'status': 'unavailable', 'database': 'unavailable'}, status_code=503)
        return {'status': 'ok', 'database': 'ok', 'schemaVersion': store.schema_version() or SCHEMA_VERSION}

    @api.get('/config', tags=['meta'], summary='Clock and booking rules the UI needs')
    def config():
        now = settings.clock.now()
        return {'now': now.isoformat(timespec='minutes'), 'today': settings.clock.local('Europe/Berlin').date().isoformat(),
                'clockFrozen': settings.clock.frozen, 'testApi': settings.enable_test_api,
                'rules': {'slotMinutes': settings.slot_minutes} | rules_json(settings),
                'buildings': rooms.list_buildings()}

    @api.get('/metrics', tags=['meta'], summary='Prometheus metrics (NFR-14)', response_class=PlainTextResponse)
    def get_metrics():
        return PlainTextResponse(metrics.render(), media_type='text/plain; version=0.0.4')

    # ---------- auth and me ----------
    def set_cookie(request, response, value):
        secure = request.url.scheme == 'https' or request.headers.get('X-Forwarded-Proto') == 'https'
        response.set_cookie(COOKIE, value, httponly=True, samesite='lax', secure=secure, path='/',
                            max_age=settings.session_idle_hours * 3600)

    @api.post('/auth/login', tags=['auth'])
    def login(request: Request, response: Response, body: dict[str, Any] = Body(..., examples=[{'username': 'ada', 'password': 'ada-demo-pass'}])):
        result = users.login(body.get('username'), body.get('password'))
        set_cookie(request, response, result.pop('session'))
        user = result['user']
        request.state.access = access_mark(user['role'], user['permissions'], [d['id'] for d in user['delegators']])
        return result

    @api.post('/auth/logout', tags=['auth'])
    def logout(request: Request, response: Response):
        actor = authenticate(request, required=False)
        users.logout(request.cookies.get(COOKIE) if actor else None)
        response.delete_cookie(COOKIE, path='/')
        return {'signedOut': True}

    @api.get('/auth/me', tags=['auth'])
    def me(request: Request):
        actor = authenticate(request)
        _, csrf, _ = users.authenticate(request.cookies.get(COOKIE), None) if request.cookies.get(COOKIE) else (None, None, None)
        return {'user': users.me(actor), 'csrfToken': csrf}

    @api.post('/auth/password', tags=['auth'])
    def change_password(request: Request, actor: Actor = Depends(current), body: dict[str, Any] = OBJECT):
        return users.change_password(actor, body.get('currentPassword'), body.get('newPassword'), request.cookies.get(COOKIE))

    @api.get('/me/tokens', tags=['me'])
    def list_tokens(actor: Actor = Depends(current)):
        return users.list_tokens(actor)

    @api.post('/me/tokens', tags=['me'], status_code=201)
    def create_token(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'name': 'api tests'}])):
        return users.create_token(actor, body.get('name'))

    @api.delete('/me/tokens/{token_id}', tags=['me'])
    def revoke_token(token_id: str, actor: Actor = Depends(current)):
        return users.revoke_token(actor, token_id)

    @api.get('/me/notifications', tags=['me'])
    def inbox(actor: Actor = Depends(current), unread: bool = False, limit: int | None = None, cursor: str | None = None):
        with store.read() as connection:
            return notifications.inbox(connection, actor.id, unread, limit, cursor)

    @api.post('/me/notifications/read-all', tags=['me'])
    def read_all(actor: Actor = Depends(current)):
        with store.write() as connection:
            notifications.mark_read(connection, settings, actor.id)
            return notifications.inbox(connection, actor.id, False, 1, None) | {'notifications': []}

    @api.post('/me/notifications/{notification_id}/read', tags=['me'])
    def read_one(notification_id: str, actor: Actor = Depends(current)):
        with store.write() as connection:
            return notifications.mark_read(connection, settings, actor.id, notification_id)

    @api.get('/me/notification-preferences', tags=['me'])
    def get_prefs(actor: Actor = Depends(current)):
        with store.read() as connection:
            return {'preferences': notifications.preferences(connection, actor.id)}

    @api.put('/me/notification-preferences', tags=['me'])
    def put_prefs(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'BOOKING_CHANGED': False}])):
        with store.write() as connection:
            return {'preferences': notifications.set_preferences(connection, actor.id, body)}

    @api.get('/me/calendar-feed', tags=['me'])
    def get_feed(actor: Actor = Depends(current)):
        return users.feed_token(actor)

    @api.post('/me/calendar-feed', tags=['me'], summary='Regenerate the private feed URL')
    def regenerate_feed(actor: Actor = Depends(current)):
        return users.feed_token(actor, regenerate=True)

    @api.get('/me/waitlist', tags=['waitlist'])
    def my_waitlist(actor: Actor = Depends(current)):
        return waitlist.mine(actor)

    # ---------- users ----------
    @api.get('/users/directory', tags=['users'], summary='Active users, for choosing attendees')
    def directory(actor: Actor = Depends(current)):
        return users.directory(actor)

    @api.get('/users', tags=['users'])
    def list_users(actor: Actor = Depends(current), limit: int | None = None, cursor: str | None = None):
        return users.list_users(actor, limit, cursor)

    @api.post('/users', tags=['users'], status_code=201)
    def create_user(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[
            {'username': 'dee', 'displayName': 'Dee Novak', 'role': 'employee', 'password': 'dee-demo-pass'}])):
        return users.create_user(actor, body)

    @api.patch('/users/{user_id}', tags=['users'])
    def update_user(user_id: str, actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'active': False}])):
        return users.update_user(actor, user_id, body)

    # ---------- buildings and closures ----------
    @api.get('/buildings', tags=['buildings'])
    def list_buildings(actor: Actor = Depends(current)):
        return {'buildings': rooms.list_buildings()}

    @api.get('/buildings/{building_id}', tags=['buildings'])
    def get_building(building_id: str, actor: Actor = Depends(current)):
        return rooms.get_building(building_id)

    @api.patch('/buildings/{building_id}', tags=['buildings'])
    def update_building(building_id: str, actor: Actor = Depends(current), cancelOutside: bool = False, body: dict[str, Any] = Body(..., examples=[
            {'openingHours': {'mon': ['08:00', '18:00'], 'fri': ['08:00', '14:00']}}])):
        return rooms.update_building(actor, building_id, body, cancelOutside)

    # ---------- configuration (CONF) ----------
    @api.get('/settings', tags=['settings'], summary='The booking rules, their defaults and allowed values')
    def get_settings(actor: Actor = Depends(current)):
        return configuration.show(actor)

    @api.patch('/settings', tags=['settings'], summary='Change booking rules while the app runs; null restores the default')
    def update_settings(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'horizonDays': 90, 'quotaActiveBookings': None}])):
        return configuration.update(actor, body)

    @api.get('/buildings/{building_id}/schedule', tags=['buildings'], summary='Day view of every room in one call')
    def building_schedule(building_id: str, date: str, actor: Actor = Depends(current)):
        return rooms.building_schedule(actor, building_id, date)

    @api.get('/closures', tags=['closures'])
    def list_closures(actor: Actor = Depends(current), buildingId: str | None = None, date_from: str | None = Query(None, alias='from'),
                      date_to: str | None = Query(None, alias='to')):
        return closures.list(buildingId, date_from, date_to)

    @api.post('/buildings/{building_id}/closures', tags=['closures'], status_code=201)
    def create_closure(building_id: str, actor: Actor = Depends(current), confirm: bool = False,
                       body: dict[str, Any] = Body(..., examples=[{'name': 'Fire drill', 'date': '2027-01-06', 'start': '09:00', 'end': '10:00'}])):
        return closures.create(actor, building_id, body, confirm)

    @api.delete('/closures/{closure_id}', tags=['closures'])
    def delete_closure(closure_id: str, actor: Actor = Depends(current)):
        return closures.delete(actor, closure_id)

    # ---------- floors (ROOM-09) ----------
    @api.get('/floors', tags=['floors'])
    def list_floors(actor: Actor = Depends(current), buildingId: str | None = None, includeRemoved: bool = False):
        return floors.list(actor, buildingId, includeRemoved)

    @api.post('/buildings/{building_id}/floors', tags=['floors'], status_code=201)
    def create_floor(building_id: str, actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'id': 5, 'name': 'Library'}])):
        return floors.create(actor, building_id, body)

    @api.patch('/buildings/{building_id}/floors/{floor_id}', tags=['floors'], summary='Rename, remove (active: false) or restore (active: true)')
    def update_floor(building_id: str, floor_id: int, actor: Actor = Depends(current),
                     body: dict[str, Any] = Body(..., examples=[{'name': 'Library and quiet zone'}])):
        return floors.update(actor, building_id, floor_id, body)

    # ---------- rooms ----------
    @api.get('/rooms', tags=['rooms'])
    def list_rooms(actor: Actor = Depends(current), buildingId: str | None = None, floor: int | None = None,
                   minCapacity: int | None = Query(None, ge=1), equipment: str | None = Query(None, description='Comma-separated, all required'),
                   accessibility: str | None = Query(None, description='Comma-separated, all required'),
                   date: str | None = None, start: str | None = None, end: str | None = None, onlyAvailable: bool = False,
                   includeInactive: bool = False,
                   q: str | None = Query(None, max_length=MAX_LENGTH, description='Part of a name or title; small typing mistakes are forgiven when nothing matches exactly (SRCH-08)')):
        return rooms.list_rooms(actor, buildingId, floor, minCapacity, equipment, accessibility, date, start, end, onlyAvailable, includeInactive, q)

    @api.post('/rooms', tags=['rooms'], status_code=201)
    def create_room(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[
            {'id': 'R-HARBOUR', 'buildingId': 'B-HQ', 'name': 'Harbour', 'floor': 4, 'capacity': 6, 'sizeM2': 20,
             'notes': 'Quiet side of the building', 'activeFrom': '2027-02-01', 'activeTo': '2027-12-31', 'bookable': True, 'equipment': ['screen'], 'accessibility': []}])):
        return rooms.create_room(actor, body)

    @api.get('/rooms/{room_id}', tags=['rooms'])
    def get_room(room_id: str, actor: Actor = Depends(current)):
        return rooms.get_room(actor, room_id)

    @api.patch('/rooms/{room_id}', tags=['rooms'])
    def update_room(room_id: str, actor: Actor = Depends(current), confirm: bool = False, cancelOutside: bool = False,
                    body: dict[str, Any] = Body(..., examples=[{'capacity': 6, 'activeFrom': '2027-02-01', 'activeTo': None, 'bookable': False, 'offLimitsFrom': '2027-03-01T12:00',
                                                                'policies': {'bufferMinutes': 10}}])):
        return rooms.update_room(actor, room_id, body, confirm, cancelOutside)

    @api.post('/rooms/{room_id}/deactivate', tags=['rooms'])
    def deactivate_room(room_id: str, actor: Actor = Depends(current)):
        return rooms.set_active(actor, room_id, False)

    @api.post('/rooms/{room_id}/activate', tags=['rooms'])
    def activate_room(room_id: str, actor: Actor = Depends(current)):
        return rooms.set_active(actor, room_id, True)

    @api.get('/rooms/{room_id}/schedule', tags=['rooms'], summary='Bookings, maintenance, closures and free time for one day')
    def schedule(room_id: str, date: str, actor: Actor = Depends(current)):
        return rooms.schedule(actor, room_id, date)

    @api.get('/rooms/{room_id}/week', tags=['rooms'], summary='Monday-to-Sunday schedule containing date')
    def week(room_id: str, date: str, actor: Actor = Depends(current)):
        return rooms.week(actor, room_id, date)

    @api.get('/rooms/{room_id}/maintenance', tags=['maintenance'])
    def list_maintenance(room_id: str, actor: Actor = Depends(current), date: str | None = None):
        return closures.list_maintenance(room_id, date)

    @api.post('/rooms/{room_id}/maintenance', tags=['maintenance'], status_code=201)
    def add_maintenance(room_id: str, actor: Actor = Depends(current), cancelOverlapping: bool = False,
                        body: dict[str, Any] = Body(..., examples=[{'date': '2027-01-05', 'start': '12:00', 'end': '14:00', 'reason': 'Projector repair'}])):
        return closures.add_maintenance(actor, room_id, body, cancelOverlapping)

    @api.delete('/maintenance/{block_id}', tags=['maintenance'])
    def remove_maintenance(block_id: str, actor: Actor = Depends(current)):
        return closures.remove_maintenance(actor, block_id)

    @api.get('/find-time', tags=['rooms'], summary='First 10 free slots of a given length (SRCH-07)')
    def find_time(actor: Actor = Depends(current), date_from: str = Query(..., alias='from'), date_to: str = Query(..., alias='to'),
                  duration: int = Query(...), minCapacity: int | None = Query(None, ge=1), roomIds: str | None = None,
                  buildingId: str | None = None, equipment: str | None = None):
        return rooms.find_time(actor, date_from, date_to, duration, minCapacity, roomIds, buildingId, equipment)

    # ---------- bookings ----------
    @api.get('/bookings', tags=['bookings'])
    def list_bookings(actor: Actor = Depends(current), date: str | None = None, date_from: str | None = Query(None, alias='from'),
                      date_to: str | None = Query(None, alias='to'), roomId: str | None = None, buildingId: str | None = None,
                      organizer: str | None = None, status: str | None = Query(None, description='Comma-separated statuses'),
                      mine: bool = False, seriesId: str | None = None, limit: int | None = None, cursor: str | None = None,
                      q: str | None = Query(None, max_length=MAX_LENGTH, description='Part of a name or title; small typing mistakes are forgiven when nothing matches exactly (SRCH-08)')):
        return bookings.list(actor, date, date_from, date_to, roomId, buildingId, organizer, status, mine, seriesId, limit, cursor, q)

    @api.post('/bookings', tags=['bookings'], status_code=201,
              responses={200: {'description': 'Replay of an earlier request with the same requestKey'}})
    def create_booking(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{
            'roomId': 'R-CEDAR', 'title': 'Test strategy sync', 'attendeeCount': 6, 'date': '2027-01-05', 'start': '10:00', 'end': '11:00',
            'requestKey': 'K-ada-1', 'private': False, 'attendees': ['U-BO']}])):
        booking, created = bookings.create(actor, body)
        return booking if created else JSONResponse(booking, status_code=200)

    @api.get('/bookings/{booking_id}', tags=['bookings'])
    def get_booking(booking_id: str, response: Response, actor: Actor = Depends(current)):
        booking = bookings.get(actor, booking_id)
        response.headers['ETag'] = f'"{booking["version"]}"'
        return booking

    @api.patch('/bookings/{booking_id}', tags=['bookings'], summary='Reschedule or edit (send If-Match with the version)')
    def update_booking(booking_id: str, response: Response, actor: Actor = Depends(current), if_match: str | None = Header(None),
                       body: dict[str, Any] = Body(..., examples=[{'start': '14:00', 'end': '15:30'}])):
        booking = bookings.update(actor, booking_id, body, if_match)
        response.headers['ETag'] = f'"{booking["version"]}"'
        return booking

    @api.get('/bookings/{booking_id}/other-rooms', tags=['bookings'], summary='Up to 3 rooms this booking could move to at the same time')
    def other_rooms(booking_id: str, actor: Actor = Depends(current)):
        return bookings.other_rooms(actor, booking_id)

    @api.post('/bookings/{booking_id}/cancel', tags=['bookings'])
    def cancel_booking(booking_id: str, actor: Actor = Depends(current), if_match: str | None = Header(None),
                       body: dict[str, Any] | None = Body(None, examples=[{'reason': 'Moved online'}])):
        return bookings.cancel(actor, booking_id, (body or {}).get('reason'), if_match)

    @api.post('/bookings/{booking_id}/approve', tags=['approval'])
    def approve(booking_id: str, actor: Actor = Depends(current), if_match: str | None = Header(None)):
        return bookings.decide(actor, booking_id, True, if_match=if_match)

    @api.post('/bookings/{booking_id}/reject', tags=['approval'])
    def reject(booking_id: str, actor: Actor = Depends(current), if_match: str | None = Header(None),
               body: dict[str, Any] = Body(..., examples=[{'reason': 'Room reserved for training'}])):
        return bookings.decide(actor, booking_id, False, body.get('reason'), if_match)

    @api.post('/bookings/{booking_id}/check-in', tags=['check-in'])
    def check_in(booking_id: str, actor: Actor = Depends(current)):
        return bookings.check_in(actor, booking_id)

    @api.post('/bookings/{booking_id}/end', tags=['check-in'], summary='End a meeting that has started sooner than booked')
    def end_early(booking_id: str, actor: Actor = Depends(current)):
        return bookings.end_early(actor, booking_id)

    @api.get('/bookings/{booking_id}/history', tags=['bookings'])
    def history(booking_id: str, actor: Actor = Depends(current)):
        return bookings.history(actor, booking_id)

    @api.get('/bookings/{booking_id}/calendar.ics', tags=['calendar'], response_class=PlainTextResponse)
    def booking_calendar(booking_id: str, actor: Actor = Depends(current)):
        with store.read() as connection:
            text = booking_ics(connection, settings, actor, load_row(connection, booking_id))
        return Response(text, media_type='text/calendar; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{booking_id}.ics"'})

    # ---------- series ----------
    @api.post('/series', tags=['series'], status_code=201)
    def create_series(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{
            'roomId': 'R-ATLAS', 'title': 'Team stand-up', 'attendeeCount': 4, 'date': '2027-01-11', 'start': '09:00', 'end': '09:15',
            'requestKey': 'standup-2027', 'recurrence': {'frequency': 'weekly', 'weekdays': [0, 2], 'count': 8}, 'mode': 'skip_conflicts'}])):
        result, created = series.create(actor, body)
        return result if created else JSONResponse(result, status_code=200)

    @api.get('/series/{series_id}', tags=['series'])
    def get_series(series_id: str, actor: Actor = Depends(current)):
        return series.get(actor, series_id)

    @api.patch('/series/{series_id}', tags=['series'])
    def update_series(series_id: str, actor: Actor = Depends(current), scope: str = 'all', fromBookingId: str | None = None,
                      body: dict[str, Any] = Body(..., examples=[{'start': '09:15', 'end': '09:30'}])):
        return series.update(actor, series_id, scope, fromBookingId, body)

    @api.post('/series/{series_id}/cancel', tags=['series'])
    def cancel_series(series_id: str, actor: Actor = Depends(current), scope: str = 'all', fromBookingId: str | None = None,
                      body: dict[str, Any] | None = Body(None)):
        return series.cancel(actor, series_id, scope, fromBookingId, (body or {}).get('reason'))

    # ---------- waitlist ----------
    @api.get('/waitlist', tags=['waitlist'], summary="Everyone's entries, for facility admins and auditors (BR-25)")
    def list_waitlist(actor: Actor = Depends(current), status: str | None = Query(None, description='Comma-separated statuses'),
                      buildingId: str | None = None, contact: str | None = None, limit: int | None = None, cursor: str | None = None):
        return waitlist.everyone(actor, status, buildingId, contact, limit, cursor)

    @api.patch('/waitlist/{entry_id}', tags=['waitlist'], summary='Change the date, time or contact person of a waiting entry (admins)')
    def update_waitlist(entry_id: str, actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'userId': 'U-ADA'}])):
        return waitlist.update(actor, entry_id, body)

    @api.post('/waitlist', tags=['waitlist'], status_code=201)
    def join_waitlist(actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'roomId': 'R-CEDAR', 'date': '2027-01-05', 'start': '10:00', 'end': '11:00'}])):
        entry, created = waitlist.join(actor, body)
        return entry if created else JSONResponse(entry, status_code=200)

    @api.post('/waitlist/{entry_id}/claim', tags=['waitlist'], status_code=201)
    def claim(entry_id: str, actor: Actor = Depends(current), body: dict[str, Any] = Body(..., examples=[{'title': 'Planning', 'attendeeCount': 4, 'requestKey': 'claim-1'}])):
        return waitlist.claim(actor, entry_id, body)

    @api.delete('/waitlist/{entry_id}', tags=['waitlist'])
    def leave_waitlist(entry_id: str, actor: Actor = Depends(current)):
        return waitlist.leave(actor, entry_id)

    # ---------- help and support (SUP) ----------
    @api.post('/support/requests', tags=['support'], status_code=201)
    def create_support_request(actor: Actor = Depends(current), body: Any = Body(..., examples=[{
            'topic': 'ROOM', 'roomId': 'R-CEDAR', 'subject': 'Projector flickers', 'message': 'The projector in Cedar flickers.',
            'requestKey': 'support-1'}])):
        request, created = support.create(actor, body)
        return request if created else JSONResponse(request, status_code=200)

    @api.get('/me/support-requests', tags=['support'])
    def my_support_requests(actor: Actor = Depends(current), limit: int | None = None, cursor: str | None = None):
        return support.mine(actor, limit, cursor)

    @api.get('/support/inbox', tags=['support'])
    def support_inbox(actor: Actor = Depends(current), status: str | None = None, topic: str | None = None,
                      includeClosed: bool = False, limit: int | None = None, cursor: str | None = None):
        return support.inbox(actor, status, topic, includeClosed, limit, cursor)

    @api.get('/support/requests/{request_id}', tags=['support'])
    def get_support_request(request_id: str, actor: Actor = Depends(current)):
        return support.get(actor, request_id)

    @api.post('/support/requests/{request_id}/messages', tags=['support'])
    def reply_support_request(request_id: str, actor: Actor = Depends(current), if_match: str | None = Header(None),
                              body: Any = Body(..., examples=[{'message': 'Thanks, it works again.'}])):
        return support.reply(actor, request_id, body, if_match)

    @api.post('/support/requests/{request_id}/close', tags=['support'])
    def close_support_request(request_id: str, actor: Actor = Depends(current), if_match: str | None = Header(None),
                              body: Any = Body(None, examples=[{'resolution': 'Projector lamp replaced.'}])):
        return support.close(actor, request_id, body, if_match)

    @api.post('/support/requests/{request_id}/reopen', tags=['support'])
    def reopen_support_request(request_id: str, actor: Actor = Depends(current)):
        return support.reopen(actor, request_id)

    # ---------- reports and audit ----------
    def report(kind, actor, date_from, date_to, building_id, room_id, fmt):
        actor.require('reports')
        with store.read() as connection:
            if kind == 'utilization':
                data = reports.utilization(connection, date_from, date_to, building_id, room_id)
                rows = data['rows']
            elif kind == 'no-shows':
                data = reports.no_shows(connection, date_from, date_to, building_id)
                rows = [r | {'kind': 'room'} for r in data['rooms']] + [r | {'kind': 'organizer'} for r in data['organizers']]
            else:
                data = reports.right_sizing(connection, date_from, date_to, building_id)
                rows = data['rows']
        if fmt == 'csv':
            return csv_response(reports.to_csv(kind, rows), f'{kind}-{data["from"]}-{data["to"]}.csv')
        if fmt not in (None, 'json'):
            raise validation('format must be json or csv', 'format')
        return data

    for kind in ('utilization', 'no-shows', 'right-sizing'):
        def endpoint(actor: Actor = Depends(current), date_from: str = Query(..., alias='from'), date_to: str = Query(..., alias='to'),
                     buildingId: str | None = None, roomId: str | None = None, format: str | None = None, _kind=kind):
            return report(_kind, actor, date_from, date_to, buildingId, roomId, format)
        api.add_api_route(f'/reports/{kind}', endpoint, methods=['GET'], tags=['reports'], name=f'report_{kind}')

    @api.get('/audit', tags=['audit'])
    def get_audit(actor: Actor = Depends(current), date_from: str | None = Query(None, alias='from'), date_to: str | None = Query(None, alias='to'),
                  actorId: str | None = Query(None, alias='actor'), entity: str | None = None, entityId: str | None = None,
                  category: str | None = Query(None, description='Comma-separated categories, see /audit/event-types'),
                  action: str | None = None, format: str | None = None, limit: int | None = None, cursor: str | None = None):
        actor.require('audit')
        filters = {'date_from': date_from, 'date_to': date_to, 'actor': actorId, 'entity': entity, 'entity_id': entityId, 'action': action,
                   'category': category}
        with store.read() as connection:
            waiting = waiting_for(connection, actor)

            def seen(entry):
                return readable(entry, actor, waiting)        # private bookings stay private here too (BR-17)
            if format == 'csv':
                return csv_response(audit_log.to_csv([seen(e) for e in audit_log.query(connection, **filters)]), 'audit.csv')
            if format not in (None, 'json'):
                raise validation('format must be json or csv', 'format')
            return audit_log.listing(connection, limit, cursor, seen, **filters)

    @api.get('/audit/event-types', tags=['audit'], summary='The categories of events, and the actions in each (AUD-05)')
    def audit_event_types(actor: Actor = Depends(current)):
        actor.require('audit')
        return {'categories': [{'id': category, 'actions': list(actions)} for category, actions in audit_log.CATEGORIES.items()]}

    # ---------- workshop seat desk (hackathon PRD v1.1) ----------
    @api.get('/sessions', tags=['workshop seats'], dependencies=[Depends(workshop_guard)])
    def sessions():
        return {'sessions': workshops.sessions()}

    @api.post('/reservations', tags=['workshop seats'], status_code=201, dependencies=[Depends(workshop_guard)])
    def reserve(body: Any = Body(..., examples=[{'sessionId': 'CT-101', 'attendeeAlias': 'Ada', 'requestKey': 'K1'}])):
        reservation, created = workshops.reserve(as_dict(body))
        return reservation if created else JSONResponse(reservation, status_code=200)

    @api.get('/reservations/{reservation_id}', tags=['workshop seats'], dependencies=[Depends(workshop_guard)])
    def get_reservation(reservation_id: str):
        return workshops.get(reservation_id)

    @api.post('/reservations/{reservation_id}/cancel', tags=['workshop seats'], dependencies=[Depends(workshop_guard)])
    def cancel_reservation(reservation_id: str):
        return workshops.cancel(reservation_id)

    # ---------- test support (TEST-01..06), only with ENABLE_TEST_API=1 ----------
    if settings.enable_test_api:
        @api.post('/test/reset', tags=['test support'], summary='Reset fixture data to a seed profile')
        def test_reset(profile: str = 'empty', demo: bool = False):
            store.reset('demo' if demo else profile)
            configuration.load()
            return {'reset': True, 'profile': 'demo' if demo else profile}

        @api.get('/test/clock', tags=['test support'])
        def get_clock():
            return {'now': settings.clock.now().isoformat(timespec='minutes'), 'frozen': settings.clock.frozen}

        @api.post('/test/clock', tags=['test support'], summary='Set {"now": ISO}, advance {"advanceMinutes": n}, or {"frozen": false}')
        def set_clock(body: dict[str, Any] = Body(..., examples=[{'now': '2027-01-05T09:45'}, {'advanceMinutes': 30}])):
            if 'now' in body:
                try:
                    settings.clock.set(parse_instant(str(body['now'])))
                except ValueError:
                    raise validation('now must be an ISO date-time', 'now') from None
            elif 'advanceMinutes' in body:
                if type(body['advanceMinutes']) is not int:
                    raise validation('advanceMinutes must be a whole number', 'advanceMinutes')
                settings.clock.advance(body['advanceMinutes'])
            elif body.get('frozen') is False:
                settings.clock.unfreeze()
            else:
                raise validation('Send now, advanceMinutes or frozen: false')
            return get_clock()

        @api.post('/test/jobs/{name}/run', tags=['test support'])
        def run_job(name: str):
            return jobs.run(store, settings, name)

        @api.get('/test/outbox', tags=['test support'])
        def get_outbox(recipient: str | None = None, type: str | None = None):
            with store.read() as connection:
                return {'notifications': notifications.outbox(connection, recipient, type)}

        @api.delete('/test/outbox', tags=['test support'])
        def clear_outbox():
            with store.write() as connection:
                connection.execute('DELETE FROM notifications')
            return {'cleared': True}

        @api.post('/test/session', tags=['test support'], summary='Sign in as a seeded user without the password')
        def test_session(request: Request, response: Response, body: dict[str, Any] = Body(..., examples=[{'username': 'ada'}])):
            result = users.session_for_test(body.get('username') or '')
            set_cookie(request, response, result['session'])
            return result

    app.include_router(api, prefix='/api/v1')                                                     # API-03
    app.include_router(api, include_in_schema=False)          # unversioned aliases, kept until v4

    @app.get('/calendar/{feed_token}.ics', include_in_schema=False)
    def feed(feed_token: str):
        with store.read() as connection:
            return Response(feed_ics(connection, settings, feed_token), media_type='text/calendar; charset=utf-8')

    # API-11: the generated spec describes requests only, because the routes return plain dicts. Add the response
    # contract (booking/contract.py), so /openapi.json and /docs show what each response looks like.
    generate = app.openapi

    def openapi():
        if getattr(app.state, 'contract_spec', None) is None:
            app.state.contract_spec = contract.enrich(generate())
        return app.state.contract_spec
    app.openapi = openapi
    return app
