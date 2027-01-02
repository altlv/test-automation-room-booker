"""Who is told: NOTIF-01, NOTIF-02, NOTIF-04, SUP-06, BR-22, BR-25, AUTH-07, AUTH-08. FEATURE-MAP.md, question 6.

One row per thing that happens, with exactly the people who must hear of it: nobody missing, nobody extra. A new type
of notification without a row fails the first test. Cy has the permissions for approvals and support, so the rows also
show that whoever does the work is told, not only facility admins."""
import pytest

from booking.notifications import MANDATORY, TYPES

from .conftest import MONDAY, TUESDAY, booking, outbox, run_job, set_clock

ADA, BO, CY, FRAN = 'U-ADA', 'U-BO', 'U-CY', 'U-FRAN'
SLOT = {'roomId': 'R-BOREAL', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


class World:
    def __init__(self, client, ada, bo, fran, cy):
        self.client, self.ada, self.bo, self.fran, self.cy = client, ada, bo, fran, cy

    def held(self, **values):
        return ok(self.ada.post('/bookings', json=booking(attendees=[BO], **values)))['id']

    def big(self):
        return self.held(roomId='R-EMBER', attendeeCount=14)          # more than 12 people: needs approval

    def waiting(self):
        taken = self.held()
        ok(self.fran.post('/waitlist', json=SLOT))
        ok(self.bo.post('/waitlist', json=SLOT))
        return taken

    def asked(self):
        return ok(self.ada.post('/support/requests', json={'topic': 'ROOM', 'subject': 'Cold', 'message': 'Brr', 'requestKey': 'S1'}))['id']


# what happens: (what is there before, what is done, who hears what)
EVENTS = {
    'a booking is made': (lambda w: None, lambda w, _: w.held(), {(ADA, 'BOOKING_CREATED'), (BO, 'BOOKING_CREATED')}),
    'a booking is moved': (lambda w: w.held(), lambda w, i: ok(w.ada.patch(f'/bookings/{i}', json={'start': '12:00', 'end': '13:00'})), {(ADA, 'BOOKING_CHANGED'), (BO, 'BOOKING_CHANGED')}),
    'a booking is cancelled': (lambda w: w.held(), lambda w, i: ok(w.ada.post(f'/bookings/{i}/cancel')), {(ADA, 'BOOKING_CANCELLED'), (BO, 'BOOKING_CANCELLED')}),
    'a booking waits for approval': (lambda w: None, lambda w, _: w.big(), {(ADA, 'BOOKING_PENDING'), (CY, 'BOOKING_PENDING'), (FRAN, 'BOOKING_PENDING')}),
    'an approved booking is moved and waits again': (lambda w: ok(w.fran.post(f'/bookings/{w.big()}/approve'))['id'], lambda w, i: ok(w.ada.patch(f'/bookings/{i}', json={'start': '12:00', 'end': '13:00'})),
                                                     {(ADA, 'BOOKING_CHANGED'), (BO, 'BOOKING_CHANGED'), (CY, 'BOOKING_PENDING'), (FRAN, 'BOOKING_PENDING')}),
    'a booking is approved': (lambda w: w.big(), lambda w, i: ok(w.fran.post(f'/bookings/{i}/approve')), {(ADA, 'BOOKING_APPROVED'), (BO, 'BOOKING_APPROVED')}),
    'a booking is rejected': (lambda w: w.big(), lambda w, i: ok(w.fran.post(f'/bookings/{i}/reject', json={'reason': 'Too many'})), {(ADA, 'BOOKING_REJECTED'), (BO, 'BOOKING_REJECTED')}),
    'nobody checks in': (lambda w: w.held(date=MONDAY), lambda w, _: (set_clock(w.client, '2027-01-04T10:16'), run_job(w.client, 'release-no-shows')), {(ADA, 'BOOKING_RELEASED'), (BO, 'BOOKING_RELEASED')}),
    'a booking is about to start': (lambda w: w.held(date=MONDAY), lambda w, _: (set_clock(w.client, '2027-01-04T09:45'), run_job(w.client, 'send-reminders')), {(ADA, 'BOOKING_REMINDER')}),
    'the building closes': (lambda w: w.held(), lambda w, _: ok(w.fran.post('/buildings/B-HQ/closures', params={'confirm': 'true'}, json={'name': 'Move', 'date': TUESDAY})), {(ADA, 'BOOKING_CANCELLED'), (BO, 'BOOKING_CANCELLED')}),
    'a room is taken out of service while people wait': (lambda w: w.waiting(), lambda w, _: ok(w.fran.post('/rooms/R-BOREAL/deactivate')),
                                                         {(ADA, 'BOOKING_CHANGED'), (BO, 'BOOKING_CHANGED'), (FRAN, 'WAITLIST_CHANGED'), (BO, 'WAITLIST_CHANGED')}),
    'a room is switched off': (lambda w: w.held(), lambda w, _: ok(w.fran.patch('/rooms/R-BOREAL', json={'bookable': False})), {(ADA, 'BOOKING_CHANGED'), (BO, 'BOOKING_CHANGED')}),
    'a room is switched off while a request waits': (lambda w: w.big(), lambda w, _: ok(w.fran.patch('/rooms/R-EMBER', json={'bookable': False})), {(ADA, 'BOOKING_CANCELLED'), (BO, 'BOOKING_CANCELLED')}),
    'a room gets shorter dates': (lambda w: w.held(), lambda w, _: ok(w.fran.patch('/rooms/R-BOREAL', params={'cancelOutside': 'true'}, json={'activeTo': MONDAY})), {(ADA, 'BOOKING_CHANGED'), (BO, 'BOOKING_CHANGED')}),
    'a room is switched off for what an assistant booked': (lambda w: ok(w.cy.post('/bookings', json=booking(organizerId=ADA))), lambda w, _: ok(w.fran.patch('/rooms/R-BOREAL', json={'bookable': False})), {(ADA, 'BOOKING_CHANGED'), (CY, 'BOOKING_CHANGED')}),
    'an assistant asked for a room that is switched off': (lambda w: ok(w.cy.post('/bookings', json=booking(organizerId=ADA, roomId='R-EMBER', attendeeCount=14))), lambda w, _: ok(w.fran.patch('/rooms/R-EMBER', json={'bookable': False})), {(ADA, 'BOOKING_CANCELLED'), (CY, 'BOOKING_CANCELLED')}),
    'a room is switched off and no other is free': (lambda w: (ok(w.fran.post('/bookings', json=booking(roomId='R-EMBER', requestKey='E'))), w.held(roomId='R-CEDAR', attendeeCount=12)), lambda w, _: ok(w.fran.patch('/rooms/R-CEDAR', json={'bookable': False})), {(ADA, 'BOOKING_CANCELLED'), (BO, 'BOOKING_CANCELLED')}),
    'a waited-for slot is free': (lambda w: w.waiting(), lambda w, i: ok(w.ada.post(f'/bookings/{i}/cancel')), {(ADA, 'BOOKING_CANCELLED'), (BO, 'BOOKING_CANCELLED'), (FRAN, 'WAITLIST_OFFER')}),
    'somebody asks for help': (lambda w: None, lambda w, _: w.asked(), {(CY, 'SUPPORT_NEW'), (FRAN, 'SUPPORT_NEW')}),
    'the team answers': (lambda w: w.asked(), lambda w, i: ok(w.fran.post(f'/support/requests/{i}/messages', json={'message': 'Done'})), {(ADA, 'SUPPORT_REPLY')}),
    'somebody writes again': (lambda w: w.asked(), lambda w, i: ok(w.ada.post(f'/support/requests/{i}/messages', json={'message': 'Still'})), {(CY, 'SUPPORT_NEW'), (FRAN, 'SUPPORT_NEW')}),
    'the team closes the request': (lambda w: w.asked(), lambda w, i: ok(w.fran.post(f'/support/requests/{i}/close')), {(ADA, 'SUPPORT_REPLY')}),
    'somebody closes their own request': (lambda w: w.asked(), lambda w, i: ok(w.ada.post(f'/support/requests/{i}/close')), set()),
    'an invited person leaves': (lambda w: w.held(), lambda w, _: ok(w.fran.patch('/users/U-BO', json={'active': False})), {(ADA, 'BOOKING_CHANGED')}),
    'an admin resets a password': (lambda w: None, lambda w, _: ok(w.fran.patch('/users/U-BO', json={'password': 'quite-new-pass'})), {(BO, 'PASSWORD_RESET')}),
    'permissions change': (lambda w: None, lambda w, _: ok(w.fran.patch('/users/U-BO', json={'permissions': ['rooms']})), {(BO, 'PERMISSIONS_CHANGED')}),
    'somebody may book for a person from now on': (lambda w: None, lambda w, _: ok(w.fran.patch('/users/U-BO', json={'delegates': [CY]})), {(BO, 'DELEGATION_CHANGED'), (CY, 'DELEGATION_CHANGED')}),
    'an assistant leaves': (lambda w: None, lambda w, _: ok(w.fran.patch('/users/U-CY', json={'active': False})), {(ADA, 'DELEGATION_CHANGED')}),
    'an assistant books for somebody': (lambda w: None, lambda w, _: ok(w.cy.post('/bookings', json=booking(organizerId=ADA))), {(ADA, 'BOOKING_CREATED')}),
    'somebody else ends the meeting': (lambda w: (w.held(date=MONDAY, start='09:00', end='11:00'), set_clock(w.client, '2027-01-04T09:20'))[0], lambda w, i: ok(w.bo.post(f'/bookings/{i}/end')), {(ADA, 'BOOKING_CHANGED')}),
}
# Not to be switched off besides MANDATORY: what the system does to a booking or a place in line (NOTIF-04).
BY_THE_SYSTEM = {'the building closes', 'a room is switched off', 'a room is switched off while a request waits', 'a room gets shorter dates',
                 'a room is switched off for what an assistant booked', 'an assistant asked for a room that is switched off', 'a room is switched off and no other is free', 'a room is taken out of service while people wait', 'a waited-for slot is free'}


@pytest.fixture
def world(client, ada, bo, fran, cy):
    ok(fran.patch('/users/U-CY', json={'permissions': ['approvals', 'support']}))
    return World(client, ada, bo, fran, cy)


def told_by(world, event):
    prepare, act, _ = EVENTS[event]
    prepared = prepare(world)
    before = {n['id'] for n in outbox(world.client)}
    act(world, prepared)
    return [(n['recipientId'], n['type']) for n in outbox(world.client) if n['id'] not in before]


def test_notif01_every_kind_of_notification_has_a_row():
    assert {kind for _, _, told in EVENTS.values() for _, kind in told} == set(TYPES)


@pytest.mark.parametrize('event', EVENTS)
def test_notif01_exactly_these_people_are_told_once(world, event):
    assert sorted(told_by(world, event)) == sorted(EVENTS[event][2])


@pytest.mark.parametrize('event', [e for e in EVENTS if EVENTS[e][2]])
def test_notif04_switched_off_means_silent_except_for_what_cannot_be_switched_off(world, as_user, event):
    optional = [kind for kind in TYPES if kind not in MANDATORY]
    for user in ('ada', 'bo', 'cy', 'fran'):
        ok(as_user(user).put('/me/notification-preferences', json=dict.fromkeys(optional, False)))
    expected = [(who, kind) for who, kind in EVENTS[event][2] if kind in MANDATORY or event in BY_THE_SYSTEM]
    if event == 'a waited-for slot is free':
        expected = [(FRAN, 'WAITLIST_OFFER')]          # Ada cancelled it herself; only the offer cannot be switched off
    assert sorted(told_by(world, event)) == sorted(expected)
