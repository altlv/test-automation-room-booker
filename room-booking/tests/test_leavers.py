"""AUTH-07: what a deactivated person held ends for good, and what others need goes on."""
from .conftest import MONDAY, TUESDAY, WEDNESDAY, assert_error, booking, outbox, set_clock


def ok(response):
    assert response.status_code in (200, 201), response.text
    return response.json()


def switch(fran, active, user='U-BO'):
    return ok(fran.patch(f'/users/{user}', json={'active': active}))


def test_auth07_an_api_key_stays_dead_after_the_account_comes_back(client, bo, fran):
    named = ok(bo.post('/me/tokens', json={'name': 'nightly'}))
    header = {'Authorization': f"Bearer {named['token']}"}
    assert client.get('/api/v1/bookings', headers=header).status_code == 200
    switch(fran, False)
    assert client.get('/api/v1/bookings', headers=header).status_code == 401
    switch(fran, True)
    assert client.get('/api/v1/bookings', headers=header).status_code == 401
    [entry] = [e for e in ok(fran.get('/audit', params={'entity': 'user'}))['entries'] if e['action'] == 'USER_UPDATED' and not e['after']['active']]
    assert named['id'] in entry['after']['revokedTokens'] and named['token'] not in str(entry)


def test_auth07_the_old_calendar_link_stays_dead_too(client, bo, fran):
    link = ok(bo.get('/me/calendar-feed'))['feedUrl']
    assert client.get(link).status_code == 200
    switch(fran, False)
    switch(fran, True)
    assert client.get(link).status_code == 404


def test_auth07_a_leaver_is_taken_off_future_meetings_and_the_organizer_is_told(client, ada, cy, fran):
    future = ok(ada.post('/bookings', json=booking(attendees=['U-BO', 'U-CY'], attendeeCount=5)))
    running = ok(ada.post('/bookings', json=booking(date=MONDAY, attendees=['U-BO'], requestKey='K2')))
    called_off = ok(ada.post('/bookings', json=booking(date=WEDNESDAY, attendees=['U-BO'], requestKey='K3')))
    ok(ada.post(f"/bookings/{called_off['id']}/cancel"))
    set_clock(client, '2027-01-04T10:05')
    switch(fran, False)

    def invited(held):
        now = ok(ada.get(f"/bookings/{held['id']}"))
        return [a['id'] for a in now['attendees']], now['attendeeCount'], now['version'] - held['version']
    assert invited(future) == (['U-CY'], 5, 1)          # the number of people is the organizer's to change
    assert invited(running)[0] == ['U-BO']              # a meeting under way, and one called off, stay as they were
    assert invited(called_off)[0] == ['U-BO']
    [note] = [n for n in outbox(client, type='BOOKING_CHANGED') if n['recipientId'] == 'U-ADA']
    assert note['bookingId'] == future['id'] and 'Bo Marsh is no longer invited' in note['body']
    switch(fran, True)
    assert invited(future)[0] == ['U-CY']               # and not invited again


def test_auth07_a_leaving_assistant_no_longer_books_for_others(ada, cy, fran):
    held = ok(cy.post('/bookings', json=booking(organizerId='U-ADA')))
    switch(fran, False, 'U-CY')
    people = {u['id']: u for u in ok(fran.get('/users'))['users']}
    assert people['U-ADA']['delegates'] == [] and people['U-CY']['delegators'] == []
    assert ok(ada.get(f"/bookings/{held['id']}"))['status'] == 'active'          # Ada's booking is Ada's
    back = switch(fran, True, 'U-CY')
    assert back['delegators'] == []


def test_auth07_a_leaver_no_longer_has_assistants(cy, fran):
    switch(fran, False, 'U-ADA')
    switch(fran, True, 'U-ADA')
    assert_error(cy.post('/bookings', json=booking(organizerId='U-ADA')), 403, 'FORBIDDEN')


def test_auth07_a_private_invitation_ends_as_well(ada, fran):
    held = ok(ada.post('/bookings', json=booking(title='Salary talk', private=True, attendees=['U-BO'], date=TUESDAY)))
    switch(fran, False)
    switch(fran, True)
    assert ok(fran.get(f"/bookings/{held['id']}"))['attendees'] == []
