"""What the fourth review found untested (VETTING.md): requests that lapse, and a room switched off or on, for everyone it
touches. BR-13, BR-15, BR-18, BR-22, NOTIF-01, REC-04, ROOM-05, ROOM-11. Expected values come from REQUIREMENTS.md."""
import dataclasses
import time

import pytest

from booking.db import Store
from booking.jobs import Scheduler

from .conftest import TUESDAY, WEDNESDAY, assert_error, run_job, set_clock
from .test_switched_off_rooms import book, ok, others, switch, told

SLOT = {'roomId': 'R-CEDAR', 'date': TUESDAY, 'start': '10:00', 'end': '11:00'}


def one(user, held):
    return ok(user.get(f"/bookings/{held['id']}"))


# ---------- BR-18: a request nobody decided ----------
def test_br18_the_background_scheduler_lets_a_request_lapse_on_its_own(client, ada, settings):
    held = book(ada, roomId='R-EMBER', attendeeCount=14)
    set_clock(client, f'{TUESDAY}T10:00')
    scheduler = Scheduler(Store(settings), dataclasses.replace(settings, scheduler_interval_seconds=0.05))
    scheduler.start()
    try:
        deadline = time.monotonic() + 10
        while one(ada, held)['status'] == 'pending' and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        scheduler.stop()
        scheduler.thread.join(timeout=5)
    assert one(ada, held)['status'] == 'rejected'


def test_br18_notif01_everyone_invited_hears_that_the_request_lapsed(client, ada):
    book(ada, roomId='R-EMBER', attendeeCount=14, attendees=['U-BO'], title='Team day')
    set_clock(client, f'{TUESDAY}T10:00')
    run_job(client, 'reject-stale-pending')
    for who in ('ada', 'bo'):
        [body] = told(client, who, 'Rejected: Team day')
        assert 'Nobody decided before it was due to start' in body


# ---------- a request that waits, in a room that goes ----------
def test_room11_a_request_that_waits_needs_a_new_room_too(client, ada, fran):
    held = book(ada, roomId='R-EMBER', attendeeCount=14)
    switch(fran, False, '/rooms/R-EMBER')
    assert (one(ada, held)['status'], one(ada, held)['needsNewRoom']) == ('pending', True)
    assert len(told(client, 'ada', 'Choose another room')) == 1


def test_room05_a_request_that_waits_is_cancelled_with_the_room(client, ada, fran):
    held = book(ada, roomId='R-EMBER', attendeeCount=14)
    ok(fran.post('/rooms/R-EMBER/deactivate'))
    assert one(ada, held)['status'] == 'cancelled'
    assert len(told(client, 'ada', 'Cancelled')) == 1


# ---------- ROOM-11: on again ----------
def test_room11_br22_a_slot_that_got_free_while_the_room_was_off_is_offered_when_it_is_on_again(client, ada, bo, fran):
    held = book(ada)
    ok(bo.post('/waitlist', json=SLOT))
    switch(fran, False)
    ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}))
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['waiting']
    switch(fran, True)
    assert [e['status'] for e in ok(bo.get('/me/waitlist'))['entries']] == ['offered']


def test_room11_on_again_tells_the_assistant_too_and_nobody_who_has_moved(client, ada, bo, cy, fran):
    book(cy, organizerId='U-ADA')
    moved = book(bo, start='14:00', end='15:00', requestKey='K2')
    switch(fran, False)
    ok(bo.patch(f"/bookings/{moved['id']}", json={'roomId': 'R-BOREAL'}))
    switch(fran, True)
    assert [len(told(client, who, 'Room available again')) for who in ('ada', 'cy', 'bo')] == [1, 1, 0]


# ---------- moving ----------
def test_room11_br13_the_assistant_who_booked_can_choose_the_other_room(cy, ada, fran):
    held = book(cy, organizerId='U-ADA')
    switch(fran, False)
    assert others(cy, held) == ['R-EMBER', 'R-DUNE', 'R-ATLAS']
    assert ok(cy.patch(f"/bookings/{held['id']}", json={'roomId': 'R-ATLAS'}))['roomId'] == 'R-ATLAS'
    assert one(ada, held)['needsNewRoom'] is False


GONE = {
    'under maintenance': lambda fran: ok(fran.post('/rooms/R-EMBER/maintenance', json={'date': TUESDAY, 'start': '10:30', 'end': '12:00', 'reason': 'Paint'})),
    'outside its dates': lambda fran: ok(fran.patch('/rooms/R-EMBER', json={'activeFrom': WEDNESDAY})),
    'out of service': lambda fran: ok(fran.post('/rooms/R-EMBER/deactivate')),
}


@pytest.mark.parametrize('why', GONE)
def test_room11_br13_a_room_that_cannot_be_booked_is_neither_suggested_nor_moved_into(ada, fran, why):
    held = book(ada)
    assert 'R-EMBER' in others(ada, held)
    GONE[why](fran)
    assert 'R-EMBER' not in others(ada, held)
    refused = ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-EMBER'})
    assert refused.status_code in (409, 422), refused.text
    assert one(ada, held)['roomId'] == 'R-CEDAR'


def test_br13_br15_a_whole_day_booking_can_move_although_the_day_is_full(ada, fran):
    held = book(ada, start='07:00', end='21:30')                       # the most one person may book for a day
    switch(fran, False)
    assert ok(ada.patch(f"/bookings/{held['id']}", json={'roomId': 'R-BOREAL'}))['roomId'] == 'R-BOREAL'


def test_rec04_room11_one_date_of_a_series_moves_and_the_others_stay(ada, fran):
    made = ok(ada.post('/series', json={'roomId': 'R-CEDAR', 'title': 'Stand-up', 'attendeeCount': 2, 'date': TUESDAY, 'start': '09:00', 'end': '09:15',
                                        'recurrence': {'frequency': 'daily', 'count': 2}, 'requestKey': 'S1'}))
    first, second = made['bookings']
    switch(fran, False)
    assert [one(ada, b)['needsNewRoom'] for b in (first, second)] == [True, True]
    ok(ada.patch(f"/bookings/{first['id']}", json={'roomId': 'R-ATLAS'}))
    assert [(one(ada, b)['roomId'], one(ada, b)['needsNewRoom']) for b in (first, second)] == [('R-ATLAS', False), ('R-CEDAR', True)]


# ---------- BR-18: a change that needs approval is a request of whoever made the change ----------
WALK_ROUND = {
    'more people': ('R-EMBER', lambda user, i: user.patch(f'/bookings/{i}', json={'attendeeCount': 14})),
    'another room': ('R-CEDAR', lambda user, i: user.patch(f'/bookings/{i}', json={'roomId': 'R-AURORA'})),
}


@pytest.mark.parametrize('how', WALK_ROUND)
@pytest.mark.parametrize('who, permissions', [('cy', ['approvals']), ('bo', ['approvals', 'bookings'])])
def test_br18_nobody_approves_what_needs_approval_because_of_their_own_change(as_user, ada, fran, who, permissions, how):
    ok(fran.patch(f'/users/U-{who.upper()}', json={'permissions': permissions}))
    me, (room, change) = as_user(who), WALK_ROUND[how]
    held = book(ada, roomId=room)
    assert ok(change(me, held['id']))['status'] == 'pending'
    assert_error(me.post(f"/bookings/{held['id']}/approve"), 403, 'FORBIDDEN')
    assert one(ada, held)['status'] == 'pending'
    assert ok(fran.post(f"/bookings/{held['id']}/approve"))['status'] == 'active'


def test_br18_nobody_approves_a_waiting_request_they_have_made_larger(ada, cy, fran):
    ok(fran.patch('/users/U-CY', json={'permissions': ['approvals']}))
    held = book(ada, roomId='R-EMBER', attendeeCount=13)
    ok(cy.patch(f"/bookings/{held['id']}", json={'attendeeCount': 20}))
    assert_error(cy.post(f"/bookings/{held['id']}/approve"), 403, 'FORBIDDEN')


def test_br18_a_new_title_does_not_make_it_your_request(ada, cy, fran):
    ok(fran.patch('/users/U-CY', json={'permissions': ['approvals']}))
    held = book(ada, roomId='R-EMBER', attendeeCount=13)
    ok(cy.patch(f"/bookings/{held['id']}", json={'title': 'Team day'}))
    assert ok(cy.post(f"/bookings/{held['id']}/approve"))['status'] == 'active'


# ---------- NOTIF-01: who decided ----------
def test_notif01_the_message_says_who_approved_or_rejected(client, ada, fran):
    yes, no = book(ada, roomId='R-AURORA', title='Yes'), book(ada, roomId='R-AURORA', title='No', start='14:00', end='15:00', requestKey='K2')
    ok(fran.post(f"/bookings/{yes['id']}/approve"))
    ok(fran.post(f"/bookings/{no['id']}/reject", json={'reason': 'Audit'}))
    assert told(client, 'ada', 'Approved: Yes')[0].endswith('was approved. Approved by Fran Duval.')
    assert told(client, 'ada', 'Rejected: No')[0].endswith('was rejected. Reason: Audit. Rejected by Fran Duval.')
