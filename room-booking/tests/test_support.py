"""SUP-01..09: help and support messages between people and the facility team.

Each test names the requirement it proves. The store is fresh per test (tmp_path) and the clock is frozen, so the
hourly limit and the ordering are exact."""
import json
import sqlite3

import pytest

from .conftest import assert_error, booking, outbox, set_clock


def ask(api, key='S1', **overrides):
    body = {'topic': 'ROOM', 'roomId': 'R-CEDAR', 'subject': 'Projector flickers',
            'message': 'The projector in Cedar flickers every few seconds.', 'requestKey': key}
    body.update(overrides)
    return api.post('/support/requests', json={k: v for k, v in body.items() if v is not None})


def rows(settings, table):
    db = sqlite3.connect(settings.db_path)
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute(f'SELECT * FROM {table}')]
    finally:
        db.close()


# ---------- SUP-01 create, replay, validation ----------
def test_sup01_any_signed_in_user_can_write_to_the_facility_team(ada, aud, client, settings):
    response = ask(ada)
    assert response.status_code == 201, response.text
    request = response.json()
    assert request['status'] == 'open' and request['topic'] == 'ROOM' and request['roomName'] == 'Cedar'
    assert [m['body'] for m in request['messages']] == ['The projector in Cedar flickers every few seconds.']
    assert request['messages'][0]['fromAdmin'] is False and request['requesterName'] == 'Ada Lindqvist'
    assert ask(aud, key='S-aud', topic='ACCOUNT', roomId=None).status_code == 201        # auditors may ask too
    stored = rows(settings, 'support_requests')
    assert {r['id'] for r in stored} == {request['id'], *(r['id'] for r in stored if r['requester_id'] == 'U-AUD')}
    assert rows(settings, 'support_messages')[0]['body'] == request['messages'][0]['body']


def test_sup01_the_same_request_key_returns_the_first_request_and_different_content_conflicts(ada, bo, settings):
    first = ask(ada).json()
    replay = ask(ada)
    assert replay.status_code == 200 and replay.json()['id'] == first['id']
    assert_error(ask(ada, subject='Something else'), 409, 'IDEMPOTENCY_KEY_REUSED')
    assert_error(ask(bo), 409, 'IDEMPOTENCY_KEY_REUSED')                          # another person's key
    assert len(rows(settings, 'support_requests')) == 1 and len(rows(settings, 'support_messages')) == 1


@pytest.mark.parametrize(('overrides', 'code', 'field'), [
    ({'topic': 'PRAISE'}, 'VALIDATION_ERROR', 'topic'),
    ({'subject': '   '}, 'VALIDATION_ERROR', 'subject'),
    ({'subject': 'x' * 121}, 'VALIDATION_ERROR', 'subject'),
    ({'message': ''}, 'VALIDATION_ERROR', 'message'),
    ({'message': 'x' * 4001}, 'VALIDATION_ERROR', 'message'),
    ({'message': 'bell\x07'}, 'VALIDATION_ERROR', 'message'),
    ({'requestKey': None}, 'VALIDATION_ERROR', 'requestKey'),
    ({'bookingId': 'BK-1'}, 'VALIDATION_ERROR', 'roomId'),                       # a booking and a room at once
    ({'status': 'closed'}, 'UNKNOWN_FIELD', 'status'),
], ids=['topic', 'blank-subject', 'long-subject', 'empty-message', 'long-message', 'control-char', 'no-key',
        'booking-and-room', 'client-status'])
def test_sup01_invalid_requests_are_refused_and_store_nothing(ada, settings, overrides, code, field):
    error = assert_error(ask(ada, **overrides), 400, code)
    assert error['details'][0]['field'] == field
    assert rows(settings, 'support_requests') == []


def test_sup01_limits_are_inclusive(ada):
    assert ask(ada, key='a', subject='x' * 120, message='y' * 4000).status_code == 201


def test_sup01_a_booking_reference_must_be_one_the_user_can_see(ada, bo):
    mine = ada.post('/bookings', json=booking()).json()
    assert ask(ada, key='b1', topic='BOOKING', roomId=None, bookingId=mine['id']).status_code == 201
    assert_error(ask(bo, key='b2', topic='BOOKING', roomId=None, bookingId=mine['id']), 404, 'BOOKING_NOT_FOUND')
    assert_error(ask(ada, key='b3', roomId='R-NOPE'), 404, 'ROOM_NOT_FOUND')


# ---------- SUP-02 own requests only ----------
def test_sup02_users_list_only_their_own_requests_newest_activity_first(client, ada, bo, fran):
    a1 = ask(ada, key='a1', subject='First').json()
    set_clock(client, '2027-01-04T08:10')
    a2 = ask(ada, key='a2', subject='Second').json()
    ask(bo, key='b1')
    set_clock(client, '2027-01-04T08:20')
    fran.post(f"/support/requests/{a1['id']}/messages", json={'message': 'Looking into it.'})
    listed = ada.get('/me/support-requests').json()
    assert [r['id'] for r in listed['requests']] == [a1['id'], a2['id']]
    assert listed['requests'][0]['status'] == 'answered' and 'messages' not in listed['requests'][0]


def test_sup02_someone_elses_request_is_404_exactly_like_a_missing_one(ada, bo, aud):
    request = ask(ada).json()
    for api in (bo, aud):
        other = assert_error(api.get(f"/support/requests/{request['id']}"), 404, 'SUPPORT_REQUEST_NOT_FOUND')
        missing = assert_error(api.get('/support/requests/SR-nope'), 404, 'SUPPORT_REQUEST_NOT_FOUND')
        assert other['message'] == missing['message']
        assert_error(api.post(f"/support/requests/{request['id']}/messages", json={'message': 'hi'}), 404, 'SUPPORT_REQUEST_NOT_FOUND')
        assert_error(api.post(f"/support/requests/{request['id']}/close"), 404, 'SUPPORT_REQUEST_NOT_FOUND')
    assert ada.get(f"/support/requests/{request['id']}").json()['messageCount'] == 1


def test_sup02_anonymous_callers_are_refused(anon):
    assert_error(anon.get('/me/support-requests'), 401, 'UNAUTHENTICATED')
    assert_error(ask(anon), 401, 'UNAUTHENTICATED')


# ---------- SUP-03 follow-ups and closing by the requester ----------
def test_sup03_a_follow_up_reopens_an_answered_request(ada, fran):
    request = ask(ada).json()
    fran.post(f"/support/requests/{request['id']}/messages", json={'message': 'Is it still flickering?'})
    after = ada.post(f"/support/requests/{request['id']}/messages", json={'message': 'Yes, since 9:00.'}).json()
    assert after['status'] == 'open'
    assert [(m['fromAdmin'], m['body']) for m in after['messages']] == [
        (False, request['messages'][0]['body']), (True, 'Is it still flickering?'), (False, 'Yes, since 9:00.')]


def test_sup03_a_closed_request_takes_no_more_messages(ada, fran, settings):
    request = ask(ada).json()
    closed = fran.post(f"/support/requests/{request['id']}/close", json={'resolution': 'Lamp replaced.'}).json()
    assert closed['status'] == 'closed' and closed['resolution'] == 'Lamp replaced.' and closed['closedBy'] == 'U-FRAN'
    assert_error(ada.post(f"/support/requests/{request['id']}/messages", json={'message': 'Thanks!'}), 409, 'SUPPORT_REQUEST_CLOSED')
    assert_error(fran.post(f"/support/requests/{request['id']}/messages", json={'message': 'x'}), 409, 'SUPPORT_REQUEST_CLOSED')
    assert len(rows(settings, 'support_messages')) == 1


def test_sup03_the_requester_can_close_and_closing_twice_changes_nothing(ada, settings):
    request = ask(ada).json()
    first = ada.post(f"/support/requests/{request['id']}/close").json()
    again = ada.post(f"/support/requests/{request['id']}/close", json={'resolution': 'later text'}).json()
    assert first == again and first['closedBy'] == 'U-ADA' and first['resolution'] is None
    assert rows(settings, 'support_requests')[0]['status'] == 'closed'


# ---------- SUP-04 hourly limit ----------
def test_sup04_a_sixth_new_request_within_an_hour_is_refused_with_retry_after(client, ada, settings):
    for i in range(5):
        set_clock(client, f'2027-01-04T08:{i * 10:02d}')
        assert ask(ada, key=f'k{i}').status_code == 201
    set_clock(client, '2027-01-04T08:50')
    refused = ask(ada, key='k5')
    assert_error(refused, 429, 'SUPPORT_LIMIT')
    assert refused.headers['Retry-After'] == '601'                  # the 08:00 request leaves the window at 09:00
    assert ask(ada, key='k0').status_code == 200                    # a replay is not a new request
    request_id = rows(settings, 'support_requests')[0]['id']
    assert ada.post(f'/support/requests/{request_id}/messages', json={'message': 'more'}).status_code == 200
    set_clock(client, '2027-01-04T09:01')
    assert ask(ada, key='k5').status_code == 201
    assert len(rows(settings, 'support_requests')) == 6


# ---------- SUP-05 inbox ----------
def test_sup05_the_inbox_lists_waiting_requests_oldest_first_and_hides_closed_until_asked(client, ada, bo, fran):
    old = ask(ada, key='1', subject='Old').json()
    set_clock(client, '2027-01-04T08:05')
    answered = ask(bo, key='2', subject='Answered', topic='ACCOUNT', roomId=None).json()
    set_clock(client, '2027-01-04T08:10')
    closed = ask(bo, key='3', subject='Closed').json()
    fran.post(f"/support/requests/{closed['id']}/close")
    set_clock(client, '2027-01-04T08:15')
    fran.post(f"/support/requests/{answered['id']}/messages", json={'message': 'Done.'})
    inbox = fran.get('/support/inbox').json()
    assert [r['id'] for r in inbox['requests']] == [old['id'], answered['id']] and inbox['hiddenClosed'] == 1
    everything = fran.get('/support/inbox', params={'includeClosed': 'true'}).json()
    assert [r['id'] for r in everything['requests']] == [old['id'], answered['id'], closed['id']]
    assert [r['id'] for r in fran.get('/support/inbox', params={'status': 'closed'}).json()['requests']] == [closed['id']]
    assert [r['id'] for r in fran.get('/support/inbox', params={'topic': 'ACCOUNT'}).json()['requests']] == [answered['id']]
    assert_error(fran.get('/support/inbox', params={'status': 'gone'}), 400, 'VALIDATION_ERROR')


def test_sup05_sup08_only_facility_admins_open_the_inbox(ada, aud):
    ask(ada)
    assert_error(ada.get('/support/inbox'), 403, 'FORBIDDEN')
    assert_error(aud.get('/support/inbox'), 403, 'FORBIDDEN')


# ---------- SUP-06 notifications ----------
def test_sup06_admins_hear_about_new_requests_and_follow_ups_by_subject_only(client, ada, fran):
    request = ask(ada).json()
    new = outbox(client, type='SUPPORT_NEW')
    assert [(n['recipientId'], n['subject'], n['supportRequestId']) for n in new] == [
        ('U-FRAN', 'Support request: Projector flickers', request['id'])]
    assert 'flickers every' not in new[0]['body']
    ada.post(f"/support/requests/{request['id']}/messages", json={'message': 'It got worse.'})
    assert sorted(n['subject'] for n in outbox(client, type='SUPPORT_NEW')) == [
        'Follow-up: Projector flickers', 'Support request: Projector flickers']   # same frozen minute: order not pinned


def test_sup06_a_reply_always_reaches_the_requester_even_with_notifications_switched_off(client, ada, fran):
    prefs = {kind: False for kind in ('BOOKING_CREATED', 'BOOKING_CHANGED', 'BOOKING_CANCELLED', 'SUPPORT_NEW')}
    assert ada.put('/me/notification-preferences', json=prefs).status_code == 200
    assert_error(ada.put('/me/notification-preferences', json={'SUPPORT_REPLY': False}), 400, 'VALIDATION_ERROR')
    request = ask(ada).json()
    answered = fran.post(f"/support/requests/{request['id']}/messages", json={'message': 'A technician is on the way.'}).json()
    assert answered['status'] == 'answered'
    replies = outbox(client, type='SUPPORT_REPLY')
    assert [(n['recipientId'], n['subject'], n['supportRequestId']) for n in replies] == [
        ('U-ADA', 'Reply: Projector flickers', request['id'])]
    assert 'technician' not in replies[0]['body']
    assert ada.get('/me/notifications').json()['notifications'][0]['supportRequestId'] == request['id']


# ---------- SUP-07 close, reopen, nothing deleted ----------
def test_sup07_admins_close_with_a_resolution_and_can_reopen(client, ada, fran, settings):
    request = ask(ada).json()
    fran.post(f"/support/requests/{request['id']}/close", json={'resolution': 'Lamp replaced.'})
    assert [n['subject'] for n in outbox(client, type='SUPPORT_REPLY')] == ['Closed: Projector flickers']
    reopened = fran.post(f"/support/requests/{request['id']}/reopen").json()
    assert (reopened['status'], reopened['closedAt'], reopened['closedBy']) == ('open', None, None)
    assert_error(ada.post(f"/support/requests/{request['id']}/reopen"), 403, 'FORBIDDEN')
    assert_error(fran.post(f"/support/requests/{request['id']}/close", json={'resolution': 'x' * 1001}), 400, 'VALIDATION_ERROR')
    assert len(rows(settings, 'support_requests')) == 1 and len(rows(settings, 'support_messages')) == 1


# ---------- SUP-08 audit without text ----------
def test_sup08_every_step_is_audited_without_the_subject_or_message(ada, fran, aud):
    request = ask(ada).json()
    fran.post(f"/support/requests/{request['id']}/messages", json={'message': 'On it.'})
    fran.post(f"/support/requests/{request['id']}/close")
    fran.post(f"/support/requests/{request['id']}/reopen")
    entries = [e for e in aud.get('/audit', params={'entity': 'support'}).json()['entries']]
    assert sorted(e['action'] for e in entries) == ['SUPPORT_CLOSED', 'SUPPORT_CREATED', 'SUPPORT_REOPENED', 'SUPPORT_REPLIED']
    text = json.dumps(entries)
    assert 'Projector' not in text and 'flickers' not in text and 'On it.' not in text


# ---------- SUP-09 text is data ----------
def test_sup09_markup_and_newlines_are_stored_and_returned_exactly(ada, fran):
    message = '<script>alert(1)</script>\nLine two\twith a tab & "quotes"'
    request = ask(ada, subject='<b>bold?</b>', message=message).json()
    again = fran.get(f"/support/requests/{request['id']}").json()
    assert again['subject'] == '<b>bold?</b>' and again['messages'][0]['body'] == message


def test_sup09_errors_do_not_repeat_the_callers_input(ada):
    marker = 'zq7<svg onload=1>'
    for response in (ask(ada, topic=marker), ada.get(f'/support/requests/{marker}'),
                     ada.post('/support/requests', json={'requestKey': 'x', marker: 1})):
        assert 'zq7' not in response.text, response.text


# ---------- SUP-10 replies and closes from a stale view ----------
def test_sup10_every_change_raises_the_version(ada, fran):
    request = ask(ada).json()
    assert request['version'] == 1
    path = f"/support/requests/{request['id']}"
    assert fran.post(f'{path}/messages', json={'message': 'Looking into it.'}).json()['version'] == 2
    assert fran.post(f'{path}/close', json={}).json()['version'] == 3
    assert fran.post(f'{path}/reopen').json()['version'] == 4
    assert fran.get(path).json()['version'] == 4


def test_sup10_the_second_admin_answering_from_a_stale_view_is_refused_and_nothing_is_stored(ada, fran, settings):
    request = ask(ada).json()
    path, seen = f"/support/requests/{request['id']}", f'"{request["version"]}"'
    first = fran.post(f'{path}/messages', json={'message': 'A technician is on the way.'}, headers={'If-Match': seen})
    assert first.status_code == 200
    second = fran.post(f'{path}/messages', json={'message': 'We will replace the projector.'}, headers={'If-Match': seen})
    assert_error(second, 412, 'PRECONDITION_FAILED')
    assert second.json()['error']['details'] == [{'currentVersion': 2}]
    assert [m['body'] for m in rows(settings, 'support_messages')][1:] == ['A technician is on the way.']
    assert fran.post(f'{path}/messages', json={'message': 'We will replace the projector.'}, headers={'If-Match': '"2"'}).status_code == 200


def test_sup10_closing_from_a_stale_view_is_refused(ada, fran):
    request = ask(ada).json()
    path = f"/support/requests/{request['id']}"
    ada.post(f'{path}/messages', json={'message': 'It works again now.'})
    assert_error(fran.post(f'{path}/close', json={}, headers={'If-Match': '"1"'}), 412, 'PRECONDITION_FAILED')
    assert fran.get(path).json()['status'] == 'open'


def test_sup10_without_if_match_and_with_a_malformed_one(ada, fran):
    request = ask(ada).json()
    path = f"/support/requests/{request['id']}"
    assert fran.post(f'{path}/messages', json={'message': 'No version sent.'}).status_code == 200   # optional, as for bookings
    assert_error(fran.post(f'{path}/messages', json={'message': 'x'}, headers={'If-Match': 'latest'}), 400, 'VALIDATION_ERROR')
