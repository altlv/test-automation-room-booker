// Help and support (SUP): people write to the facility team (#/help); facility admins answer from an inbox (#/support).
// Message text is always rendered with esc() and white-space: pre-wrap, never as HTML (SUP-09).
import { $, api, confirmDialog, countText, esc, formatStamp, newKey, openForm, showError, state, t, toast } from './core.js';

const TOPICS = ['BOOKING', 'ROOM', 'ACCOUNT', 'OTHER'];
const topicLabel = (topic) => t(`support.topic.${topic}`);
const statusBadge = (status) => `<span class="badge support-${esc(status)}" data-testid="support-status">${esc(t(`support.status.${status}`))}</span>`;

function rowHtml(r, admin) {
  return `<tr data-testid="support-row" data-request-id="${esc(r.id)}">
    <td data-label="${esc(t('support.subject'))}"><strong>${esc(r.subject)}</strong>${r.roomName ? `<br><span class="muted">${esc(r.roomName)}</span>` : ''}</td>
    ${admin ? `<td data-label="${esc(t('support.from'))}" data-testid="support-from">${esc(r.requesterName || r.requesterId)}</td>` : ''}
    <td data-label="${esc(t('support.topic'))}">${esc(topicLabel(r.topic))}</td>
    <td data-label="${esc(t('status'))}">${statusBadge(r.status)}</td>
    <td data-label="${esc(t('support.updated'))}">${esc(formatStamp(r.updatedAt))}</td>
    <td><button type="button" data-open="${esc(r.id)}" data-testid="support-open">${esc(t('support.open'))}</button></td>
  </tr>`;
}

function tableHtml(requests, admin, emptyText) {
  if (!requests.length) return `<p class="muted" data-testid="support-empty">${esc(emptyText)}</p>`;
  return `<table class="list" data-testid="support-table"><caption class="sr-only">${esc(t(admin ? 'support.inboxTitle' : 'support.mine'))}</caption>
    <thead><tr><th scope="col">${esc(t('support.subject'))}</th>${admin ? `<th scope="col">${esc(t('support.from'))}</th>` : ''}
    <th scope="col">${esc(t('support.topic'))}</th><th scope="col">${esc(t('status'))}</th><th scope="col">${esc(t('support.updated'))}</th>
    <th scope="col"><span class="sr-only">${esc(t('actions'))}</span></th></tr></thead>
    <tbody>${requests.map((r) => rowHtml(r, admin)).join('')}</tbody></table>`;
}

// The conversation for one request, with the actions the signed-in person may take.
// SUP-10: replies and closes carry the version this view shows (If-Match). If someone else changed the request in
// the meantime the server answers 412; the view then reloads, says so, and keeps the unsent text.
async function showThread(container, id, { admin, onChange, draft = '', changed = false }) {
  const { data: r } = await api('GET', `/support/requests/${encodeURIComponent(id)}`);
  const closed = r.status === 'closed';
  container.hidden = false;
  container.innerHTML = `<section class="card" data-testid="support-thread" data-request-id="${esc(r.id)}" aria-labelledby="thread-title">
    <h3 id="thread-title" tabindex="-1">${esc(r.subject)}</h3>
    <p class="muted">${esc(topicLabel(r.topic))}${r.roomName ? ` · ${esc(r.roomName)}` : ''}${r.bookingId ? ` · ${esc(t('support.aboutBooking'))}` : ''} · ${statusBadge(r.status)}</p>
    <ol class="thread" data-testid="support-messages">${r.messages.map((m) => `<li class="${m.fromAdmin ? 'from-team' : ''}" data-testid="support-message">
      <p class="muted"><strong>${esc(m.authorName || m.authorId)}</strong>${m.fromAdmin ? ` · ${esc(t('support.team'))}` : ''} · ${esc(formatStamp(m.createdAt))}</p>
      <p class="message-body">${esc(m.body)}</p></li>`).join('')}</ol>
    ${changed ? `<p class="changed-note" role="alert" data-testid="support-changed">${esc(t('support.changedMeanwhile'))}</p>` : ''}
    ${closed ? `<p data-testid="support-closed-note">${esc(t('support.closedNote'))}${r.resolution ? ` <strong>${esc(t('support.resolution'))}:</strong> <span data-testid="support-resolution">${esc(r.resolution)}</span>` : ''}</p>`
    : `<form data-testid="support-reply-form" novalidate>
        <label for="support-reply">${esc(t(admin ? 'support.replyAsTeam' : 'support.addMessage'))}</label>
        <textarea id="support-reply" name="message" rows="4" maxlength="4000" required aria-required="true" data-testid="support-reply">${esc(draft)}</textarea>
        <p class="error" role="alert" data-testid="support-reply-error"></p>
        <div class="actions"><button type="submit" class="primary" data-testid="support-send">${esc(t('support.send'))}</button></div>
      </form>`}
    <div class="actions">
      ${closed ? (admin ? `<button type="button" data-testid="support-reopen">${esc(t('support.reopen'))}</button>` : '')
    : `<button type="button" class="danger" data-testid="support-close">${esc(t('support.close'))}</button>`}
    </div></section>`;
  const reply = $('[data-testid="support-reply-form"]', container);
  if (reply) {
    reply.addEventListener('submit', async (event) => {
      event.preventDefault();
      const text = reply.elements.message.value;
      const error = $('[data-testid="support-reply-error"]', container);
      if (!text.trim()) { error.textContent = t('support.messageRequired'); reply.elements.message.focus(); return; }
      try {
        await api('POST', `/support/requests/${encodeURIComponent(r.id)}/messages`, { message: text }, ifMatch(r));
        toast(t('support.sent'));
        await onChange();
        await showThread(container, r.id, { admin, onChange });
      } catch (exc) {
        if (exc.status === 412) { await onChange(); await showThread(container, r.id, { admin, onChange, draft: text, changed: true }); return; }
        showError(error, exc);
      }
    });
  }
  $('[data-testid="support-close"]', container)?.addEventListener('click', async () => {
    let body = null;
    if (admin) {
      body = await new Promise((resolve) => {
        openForm({ title: t('support.close'), testid: 'support-close-dialog', submitLabel: t('support.close'),
          fields: [{ name: 'resolution', label: t('support.resolutionOptional'), type: 'textarea', max: 1000, testid: 'support-resolution-input' }],
          onSubmit: async (values) => { resolve(values.resolution ? { resolution: values.resolution } : {}); return false; } });
        $('#dialog').addEventListener('close', () => resolve(null), { once: true });
        $('#dialog [data-close]').addEventListener('click', () => resolve(null), { once: true });
      });
      if (body === null) return;
    } else if (!await confirmDialog(t('support.closeConfirm'), t('support.close'), 'support-close-confirm')) return;
    try {
      await api('POST', `/support/requests/${encodeURIComponent(r.id)}/close`, body || {}, ifMatch(r));
    } catch (exc) {
      if (exc.status !== 412) throw exc;
      await onChange();
      await showThread(container, r.id, { admin, onChange, changed: true });
      return;
    }
    toast(t('support.closed'));
    await onChange();
    await showThread(container, r.id, { admin, onChange });
  });
  $('[data-testid="support-reopen"]', container)?.addEventListener('click', async () => {
    await api('POST', `/support/requests/${encodeURIComponent(r.id)}/reopen`);
    await onChange();
    await showThread(container, r.id, { admin, onChange });
  });
  $('#thread-title', container).focus();
}

const ifMatch = (r) => ({ 'If-Match': `"${r.version}"` });

function openNewRequest(params, onCreated) {
  const rooms = [['', t('support.noRoom')], ...state.rooms.map((r) => [r.id, r.name])];
  const bookingId = params.get('bookingId');
  const fields = [
    { name: 'topic', label: t('support.topic'), type: 'select', value: bookingId ? 'BOOKING' : 'ROOM', options: TOPICS.map((x) => [x, topicLabel(x)]), testid: 'support-topic' },
    ...(bookingId ? [{ name: 'bookingId', type: 'hidden', value: bookingId }] : [{ name: 'roomId', label: t('support.room'), type: 'select', value: params.get('roomId') || '', options: rooms, testid: 'support-room' }]),
    { name: 'subject', label: t('support.subject'), required: true, maxlength: 120, testid: 'support-subject' },
    { name: 'message', label: t('support.message'), type: 'textarea', required: true, max: 4000, testid: 'support-message' },
  ];
  const key = newKey();   // one key per dialog: a double click or a retry replays instead of sending twice
  openForm({ title: t('support.newTitle'), intro: esc(t('support.newIntro')), fields, submitLabel: t('support.send'), testid: 'support-new',
    onSubmit: async (values) => {
      const body = { topic: values.topic, subject: values.subject, message: values.message, requestKey: key };
      if (values.roomId) body.roomId = values.roomId;
      if (values.bookingId) body.bookingId = values.bookingId;
      const { data } = await api('POST', '/support/requests', body);
      toast(t('support.created'));
      await onCreated(data.id);
      return false;
    } });
}

// ---------- #/help: everyone's own requests ----------
export async function renderHelp(main, params) {
  main.innerHTML = `<h2>${esc(t('nav.help'))}</h2>
    <p>${esc(t('support.helpIntro'))}</p>
    <p><button type="button" class="primary" data-testid="support-new-button">${esc(t('support.newTitle'))}</button></p>
    <h3>${esc(t('support.mine'))}</h3>
    <p class="error" role="alert" id="sp-error"></p>
    <div id="sp-list" data-testid="support-list"></div>
    <div id="sp-thread" hidden></div>`;
  const reload = async () => {
    const { data } = await api('GET', '/me/support-requests?limit=200');
    $('#sp-list').innerHTML = tableHtml(data.requests, false, t('support.noneYet'));
  };
  const open = (id) => showThread($('#sp-thread'), id, { admin: false, onChange: reload }).catch((e) => showError('#sp-error', e));
  $('#sp-list').addEventListener('click', (event) => { if (event.target.dataset.open) open(event.target.dataset.open); });
  $('[data-testid="support-new-button"]', main).addEventListener('click', () => openNewRequest(params, async (id) => { await reload(); await open(id); }));
  try { await reload(); } catch (error) { showError('#sp-error', error); }
  if (params.get('id')) await open(params.get('id'));
  if (params.get('new') || params.get('bookingId')) openNewRequest(params, async (id) => { await reload(); await open(id); });
}

// ---------- #/support: the facility team's inbox ----------
export async function renderSupportInbox(main, params) {
  main.innerHTML = `<h2>${esc(t('support.inboxTitle'))}</h2>
    <form class="filters" data-testid="support-filters">
      <label>${esc(t('status'))}<select name="status" data-testid="support-filter-status">
        <option value="">${esc(t('support.waiting'))}</option>
        ${['open', 'answered', 'closed'].map((s) => `<option value="${s}">${esc(t(`support.status.${s}`))}</option>`).join('')}</select></label>
      <label>${esc(t('support.topic'))}<select name="topic" data-testid="support-filter-topic"><option value="">${esc(t('any'))}</option>
        ${TOPICS.map((x) => `<option value="${x}">${esc(topicLabel(x))}</option>`).join('')}</select></label>
      <label class="check"><input type="checkbox" name="includeClosed" data-testid="support-show-closed"> ${esc(t('support.showClosed'))}</label>
    </form>
    <p class="muted" data-testid="support-count" aria-live="polite"></p>
    <p class="muted" data-testid="support-hidden-count" aria-live="polite"></p>
    <p class="error" role="alert" id="sp-error"></p>
    <div id="sp-list" data-testid="support-inbox"></div>
    <div id="sp-thread" hidden></div>`;
  const form = $('[data-testid="support-filters"]', main);
  const reload = async () => {
    const query = new URLSearchParams({ limit: '200' });
    if (form.status.value) query.set('status', form.status.value);
    if (form.topic.value) query.set('topic', form.topic.value);
    if (form.includeClosed.checked) query.set('includeClosed', 'true');
    const { data } = await api('GET', `/support/inbox?${query}`);
    $('#sp-list').innerHTML = tableHtml(data.requests, true, t('support.inboxEmpty'));
    $('[data-testid="support-count"]', main).textContent = countText(data.requests.length, data.total, data.unfilteredTotal);
    $('[data-testid="support-hidden-count"]', main).textContent = data.hiddenClosed ? t('support.hiddenClosed', { n: data.hiddenClosed }) : '';
  };
  const open = (id) => showThread($('#sp-thread'), id, { admin: true, onChange: reload }).catch((e) => showError('#sp-error', e));
  form.addEventListener('change', () => reload().catch((e) => showError('#sp-error', e)));
  $('#sp-list').addEventListener('click', (event) => { if (event.target.dataset.open) open(event.target.dataset.open); });
  try { await reload(); } catch (error) { showError('#sp-error', error); }
  if (params.get('id')) await open(params.get('id'));
}
