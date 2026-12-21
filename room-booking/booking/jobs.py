"""Scheduled jobs on the application clock. Each is idempotent: running twice changes things once."""
import logging
import threading

from .bookings import anonymize_old, reject_stale_pending, release_due, send_reminders
from .errors import not_found
from .users import purge_expired_sessions
from .waitlist import expire_offers

JOBS = {
    'release-no-shows': release_due,              # CHK-02
    'reject-stale-pending': reject_stale_pending,  # BR-18
    'send-reminders': send_reminders,             # NOTIF-02
    'expire-waitlist-offers': expire_offers,      # BR-22
    'anonymize-old-data': anonymize_old,          # NFR-13
    'purge-sessions': purge_expired_sessions,     # AUTH-01
}
log = logging.getLogger('room_booking.jobs')


def run(store, settings, name):
    job = JOBS.get(name)
    if job is None:
        raise not_found('JOB_NOT_FOUND', f"Unknown job. Jobs: {', '.join(JOBS)}")
    with store.write() as connection:
        changed = job(connection, settings)
    return {'job': name, 'changed': changed}


def run_all(store, settings):
    return [run(store, settings, name) for name in JOBS]


class Scheduler:
    """Runs every job each interval in a daemon thread (disabled in tests, which trigger jobs explicitly)."""

    def __init__(self, store, settings):
        self.store, self.settings = store, settings
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, name='room-booking-jobs', daemon=True)
            self.thread.start()

    def _loop(self):
        while not self.stop_event.wait(self.settings.scheduler_interval_seconds):
            try:
                for result in run_all(self.store, self.settings):
                    if result['changed']:
                        log.info('job %s changed %s', result['job'], result['changed'])
            except Exception:   # keep the loop alive; the next run retries
                log.exception('scheduled jobs failed')

    def stop(self):
        self.stop_event.set()
