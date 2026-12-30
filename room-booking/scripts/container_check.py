"""NFR-16: the container keeps its data when that data lives on a mounted volume.

Books a room in one container, removes that container, starts a new one on the same volume (what an update does) and
expects the same booking back. Then it asks a container without the volume, which must not know the booking: that shows
the volume is what kept it. Needs Docker; removes the containers and the volume it made.
Usage: docker build -t room-booking . && python scripts/container_check.py [--image room-booking]
"""
import argparse
from datetime import date, timedelta
import http.cookiejar
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid


def docker(*args):
    done = subprocess.run(['docker', *args], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"FAILED: docker {' '.join(args)}\n{done.stderr}")
    return done.stdout.strip()


class Container:
    """A running container and a signed-in user in it."""

    def __init__(self, image, volume=None):
        self.id = docker('run', '-d', '-p', '127.0.0.1::8765', *(['-v', f'{volume}:/data'] if volume else []), image)
        self.base = f"http://{docker('port', self.id, '8765/tcp').splitlines()[0]}/api/v1"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = None

    def call(self, method, path, body=None):
        headers = {'Content-Type': 'application/json'} | ({'X-CSRF-Token': self.csrf} if self.csrf else {})
        request = urllib.request.Request(self.base + path, method=method, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.opener.open(request, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def sign_in(self, name):
        for _ in range(60):
            try:
                if self.call('GET', '/health')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        else:
            raise SystemExit(f"FAILED: the app did not answer\n{docker('logs', self.id)}")
        status, body = self.call('POST', '/auth/login', {'username': name, 'password': f'{name}-demo-pass'})
        expect(status == 200, 'signed in', body)
        self.csrf = body['csrfToken']
        return self

    def replace(self):
        docker('stop', self.id)
        self.remove()

    def remove(self):
        subprocess.run(['docker', 'rm', '-f', '-v', self.id], capture_output=True)


def expect(condition, what, got):
    if not condition:
        raise SystemExit(f'FAILED: expected: {what}. Got: {json.dumps(got)[:600]}')


def book(app):
    """The first free weekday from two weeks ahead on: the container runs on the real clock and has holidays."""
    for days in range(14, 28):
        day = (date.today() + timedelta(days=days)).isoformat()
        status, booking = app.call('POST', '/bookings', {'roomId': 'R-CEDAR', 'title': 'Kept on the volume', 'attendeeCount': 2,
                                                         'date': day, 'start': '10:00', 'end': '11:00', 'requestKey': f'keep-{day}'})
        if status == 201:
            return booking
    raise SystemExit(f'FAILED: no day could be booked. Last answer: {booking}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--image', default='room-booking')
    image = parser.parse_args().image
    volume, containers = f'room-booking-check-{uuid.uuid4().hex[:8]}', []

    def start(*args):
        containers.append(Container(image, *args))
        return containers[-1].sign_in('ada')
    try:
        first = start(volume)
        booking = book(first)
        first.replace()
        status, kept = start(volume).call('GET', f"/bookings/{booking['id']}")
        expect((status, kept) == (200, booking), 'the same booking in a new container on the same volume', kept)
        status, body = start().call('GET', f"/bookings/{booking['id']}")
        expect(status == 404, 'a container without the volume does not know the booking', body)
    finally:
        for container in containers:
            container.remove()
        subprocess.run(['docker', 'volume', 'rm', '-f', volume], capture_output=True)
    print(f"PASSED: booking {booking['id']} on {booking['date']} survived replacing the container, and only because of the volume")


if __name__ == '__main__':
    main()
