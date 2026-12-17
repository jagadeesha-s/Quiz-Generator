const $ = (s) => document.querySelector(s);
let current = null, tab = 'notes', timer = null, picked = [];
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const cites = (a = []) => a.map((x) => `<span class="cite">${esc(x)}</span>`).join('');
const fmtDate = (t) => new Date(t * 1000).toLocaleString([], { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
const statusLabel = (s) => (s === 'rejected' ? 'changes requested' : String(s || '').replace(/_/g, ' '));

// ---------- shelf ----------
let lastShelf = '';
async function loadShelf() {
  const jobs = await (await fetch('/api/jobs')).json();
  const html = jobs.map((j) =>
    `<div class="job ${j.id === current ? 'on' : ''}" data-id="${j.id}"><b>${esc(j.title)}</b><small>${j.status} · ${j.id}</small><button type="button" class="job-more" data-id="${j.id}" aria-label="More options" title="More options">⋯</button></div>`).join('') || '<small>Nothing yet.</small>';
  if (html === lastShelf) return;
  lastShelf = html;
  $('#jobList').innerHTML = html;
  document.querySelectorAll('.job').forEach((el) => (el.onclick = () => openJob(el.dataset.id)));
  document.querySelectorAll('.job-more').forEach((b) => (b.onclick = (e) => { e.stopPropagation(); openMenu(b); }));
}

// ---------- shelf: three-dot menu + delete ----------
let menuEl = null;
function closeMenu() {
  if (menuEl) { menuEl.remove(); menuEl = null; }
  document.querySelectorAll('.job-more.open').forEach((b) => b.classList.remove('open'));
}
document.addEventListener('click', (e) => { if (menuEl && !menuEl.contains(e.target)) closeMenu(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenu(); });
window.addEventListener('resize', closeMenu);
document.addEventListener('scroll', closeMenu, true);

function openMenu(btn) {
  const wasOpen = btn.classList.contains('open');
  closeMenu();
  if (wasOpen) return;
  btn.classList.add('open');
  const id = btn.dataset.id;
  const title = btn.closest('.job').querySelector('b').textContent;
  menuEl = document.createElement('div');
  menuEl.className = 'job-menu';
  menuEl.innerHTML = `<button type="button" class="del"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>Delete</button>`;
  document.body.appendChild(menuEl);
  const r = btn.getBoundingClientRect();
  menuEl.style.top = r.bottom + 4 + 'px';
  menuEl.style.left = Math.max(8, r.right - menuEl.offsetWidth) + 'px';
  menuEl.querySelector('.del').onclick = (e) => { e.stopPropagation(); closeMenu(); confirmDelete(id, title); };
}

function confirmDelete(id, title) {
  const ov = document.createElement('div');
  ov.className = 'confirm-overlay';
  ov.innerHTML = `<div class="confirm-box" role="dialog" aria-modal="true">
    <h4>Are you sure you want to delete this study set?</h4>
    <small>${esc(title)} · ${esc(id)}</small>
    <div class="confirm-btns"><button type="button" class="c-cancel">Cancel</button><button type="button" class="c-del">Delete</button></div>
  </div>`;
  document.body.appendChild(ov);
  const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  ov.onclick = (e) => { if (e.target === ov) close(); };
  ov.querySelector('.c-cancel').onclick = close;
  const del = ov.querySelector('.c-del');
  del.onclick = async () => {
    del.disabled = true; del.textContent = 'Deleting…';
    try {
      const r = await fetch(`/api/jobs/${id}`, { method: 'DELETE' });
      if (!r.ok) throw new Error((await r.json()).detail || 'Delete failed');
      if (current === id) {
        clearInterval(timer); current = null;
        $('#intake').hidden = false; $('#work').hidden = true;
      }
      if (deskJob && deskJob.id === id) closeDesk();
      close();
      lastShelf = '';
      loadShelf();
      loadNotifs();
    } catch (err) {
      alert(err.message);
      close();
    }
  };
}

// ---------- intake ----------
const drop = $('#drop');
drop.onclick = () => $('#files').click();
['dragover', 'dragenter'].forEach((e) => drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach((e) => drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', (ev) => setFiles(ev.dataTransfer.files));
$('#files').onchange = (e) => setFiles(e.target.files);
function setFiles(fl) { picked = [...fl]; $('#fileNames').textContent = picked.map((f) => f.name).join(', ') || 'or click to browse'; }

$('#newBtn').onclick = () => { clearInterval(timer); current = null; $('#intake').hidden = false; $('#work').hidden = true; lastShelf = ''; loadShelf(); };

$('#intakeForm').onsubmit = async (e) => {
  e.preventDefault();
  if (!picked.length) return alert('Add at least one file');
  const btn = $('#goBtn'); btn.disabled = true; btn.textContent = 'Indexing…';
  const fd = new FormData();
  fd.append('title', $('#title').value);
  fd.append('num_questions', $('#numQ').value);
  fd.append('difficulty', $('#diff').value);
  picked.forEach((f) => fd.append('files', f));
  try {
    const r = await fetch('/api/jobs', { method: 'POST', body: fd });
    if (!r.ok) throw new Error((await r.json()).detail);
    const { id } = await r.json();
    await fetch(`/api/jobs/${id}/start`, { method: 'POST' });
    openJob(id);
  } catch (err) { alert(err.message); }
  btn.disabled = false; btn.textContent = 'Index & generate →';
};

// ---------- shared renderers (used by the workspace AND the Teacher Desk) ----------
function notesHTML(n) {
  if (!n) return '<p>The Content Analyst is reading your material…</p>';
  return `<p style="font:italic 18px var(--serif)">${esc(n.summary)}</p>` +
    (n.topics || []).map((t) => `<div class="topic"><h4><mark>${esc(t.title)}</mark> ${cites(t.sources)}</h4><ul>${t.key_points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul></div>`).join('') +
    `<h4 style="font-family:var(--serif)">Glossary</h4><div class="gloss">${(n.glossary || []).map((g) => `<div><b>${esc(g.term)}</b> ${cites(g.sources)}<br>${esc(g.definition)}</div>`).join('')}</div>`;
}

function quizHTML(j, removable) {
  if (!j.quiz) return '<p>Questions are being drafted…</p>';
  return j.quiz.map((q, i) => {
    const r = q.review;
    const b = [];
    if (r) b.push(`<span class="badge ${r.final === 'supported' ? 'ok' : 'bad'}">${r.final === 'supported' ? 'supported by material' : 'unsupported'}</span>`);
    if (r?.specialist) b.push(`<span class="badge ${r.specialist.factually_correct ? 'ok' : 'bad'}">specialist (A2A): ${r.specialist.factually_correct ? 'agrees' : 'disagrees'}</span>`);
    if (q.revisions) b.push(`<span class="badge rev">revised ×${q.revisions}</span>`);
    return `<div class="q ${q.status === 'flagged' ? 'flagged' : ''}">
      ${removable ? `<button type="button" class="rm" data-id="${q.id}">Remove</button>` : ''}
      <h4>${i + 1}. ${esc(q.question)}</h4>
      ${q.options.map((o, k) => `<div class="opt ${k === q.answer_index ? 'ans' : ''}">${'ABCD'[k]}. ${esc(o)}</div>`).join('')}
      <p style="font-size:14px"><b>Why:</b> ${esc(q.explanation)} ${cites(q.source_ids)}</p>
      <div class="badges">${b.join('')}</div>
      ${r?.rag?.evidence ? `<div class="ev">“${esc(r.rag.evidence)}” — ${esc(r.rag.source_id || '')}</div>` : ''}
      ${r?.reason ? `<div class="ev" style="border-color:var(--red)">${esc(r.reason)}</div>` : ''}
    </div>`;
  }).join('');
}

// ---------- workspace ----------
async function openJob(id) {
  current = id; $('#intake').hidden = true; $('#work').hidden = false;
  clearInterval(timer);
  await refresh();
  timer = setInterval(refresh, 1800);
}

async function refresh() {
  if (!current) return;
  const r = await fetch(`/api/jobs/${current}`);
  if (!r.ok) return;
  const j = await r.json();
  window.job = j;
  $('#wTitle').textContent = j.title;
  const st = $('#wStatus'); st.textContent = statusLabel(j.status); st.className = 'status ' + j.status;
  renderRelay(j); renderTab(); loadShelf();
  if (['awaiting_approval', 'approved', 'rejected', 'failed'].includes(j.status)) clearInterval(timer);
}

function renderRelay(j) {
  const order = ['intake', 'analyst', 'quiz', 'review', 'revise', 'approval', 'stored'];
  const at = order.indexOf(j.stage);
  const nodes = [
    ['n8n', 'Trigger', 0], ['Agent 1', 'Content Analyst', 1], ['Agent 2', 'Quiz Creator', 2],
    ['Agent 3', 'Accuracy Reviewer', 3], ['A2A', 'Subject Specialist', 3],
  ];
  const finished = ['awaiting_approval', 'approved', 'rejected'].includes(j.status);
  $('#relay').innerHTML = nodes.map(([k, n, i]) => {
    let cls = finished || at > i + (i === 3 ? 1 : 0) ? 'done' : (at === i || (i === 3 && (j.stage === 'revise')) || (i === 2 && j.stage === 'revise')) ? 'active' : '';
    if (i === 0 && j.status !== 'uploaded') cls = 'done';
    return `<div class="node ${cls}"><small>${k}</small><b>${n}</b></div>`;
  }).join('');
}

document.querySelectorAll('.tabs button').forEach((b) => (b.onclick = () => {
  tab = b.dataset.tab;
  document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('on', x === b));
  renderTab();
}));

function renderTab() {
  const j = window.job, el = $('#tabBody');
  if (!j) return;
  if (tab === 'notes') {
    el.innerHTML = notesHTML(j.notes);
  } else if (tab === 'quiz') {
    el.innerHTML = quizHTML(j, false);
  } else if (tab === 'review') {
    const rep = j.report;
    el.innerHTML = !rep ? '<p>No review yet.</p>' :
      `<p>Specialist agent: <b>${esc(rep.specialist)}</b></p><table class="ledger"><tr><th>Round</th><th>Unsupported questions</th><th>Result</th></tr>` +
      rep.rounds.map((r) => `<tr><td>${r.round}</td><td>${r.unsupported.join(', ') || '—'}</td><td>${r.unsupported.length ? 'sent back to Quiz Creator' : 'all supported'}</td></tr>`).join('') + '</table>';
  } else {
    el.innerHTML = `<div class="log">${(j.log || []).map((l) => `<div>${l.t} · <b>${esc(l.agent)}</b> — ${esc(l.msg)}</div>`).join('')}</div>`;
  }
}

// ---------- Teacher Desk (modal, independent of the selected study set) ----------
let deskJob = null, deskTab = 'notes', deskMode = null;
const deskOv = $('#deskOverlay'), deskBody = $('#deskBody');

function openDesk() {
  deskOv.hidden = false;
  document.body.style.overflow = 'hidden';
  renderCodeScreen();
}
function closeDesk() {
  deskOv.hidden = true; deskJob = null; deskMode = null;
  document.body.style.overflow = '';
}
$('#deskBtn').onclick = () => { closeNotifs(); openDesk(); };
$('#deskClose').onclick = closeDesk;
deskOv.addEventListener('mousedown', (e) => { if (e.target === deskOv) closeDesk(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !deskOv.hidden && !document.querySelector('.confirm-overlay')) closeDesk(); });

function renderCodeScreen(msg = '') {
  deskJob = null; deskMode = null;
  deskBody.innerHTML = `
    <h3>Enter Chat Code</h3>
    <p class="sub">Ask the student for the code shown on their Shelf, e.g. <b>850ed841</b>.</p>
    <form id="codeForm" autocomplete="off">
      <label>Chat Code<input id="deskCode" class="code-in" maxlength="8" placeholder="850ed841" spellcheck="false" required /></label>
      <div class="row btns"><button class="primary" id="codeBtn">Open Study Set</button></div>
      <p class="msg err" id="codeMsg">${esc(msg)}</p>
    </form>`;
  const input = $('#deskCode');
  input.focus();
  $('#codeForm').onsubmit = async (e) => {
    e.preventDefault();
    const code = input.value.trim().toLowerCase();
    const btn = $('#codeBtn'), m = $('#codeMsg');
    if (!/^[0-9a-f]{8}$/.test(code)) { m.textContent = 'A Chat Code is 8 letters/numbers, for example 850ed841.'; return; }
    btn.disabled = true; btn.textContent = 'Opening…'; m.textContent = '';
    try {
      deskTab = 'notes';
      await loadDeskJob(code);
    } catch (err) {
      m.textContent = '✗ ' + err.message;
      btn.disabled = false; btn.textContent = 'Open Study Set';
    }
  };
}

async function loadDeskJob(code) {
  const r = await fetch(`/api/teacher/open/${encodeURIComponent(code)}`);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || 'Could not open this study set');
  renderReview(d);
}

function renderReview(j, flash = '') {
  deskJob = j; deskMode = null;
  const canDecide = j.status === 'awaiting_approval';
  const decided = j.approval && ['approved', 'rejected'].includes(j.status);
  const flagged = (j.quiz || []).filter((q) => q.status === 'flagged').length;
  let name = '';
  try { name = localStorage.getItem('sa_teacher') || ''; } catch (_) {}

  deskBody.innerHTML = `
    <div class="rv-head">
      <div><h3>${esc(j.title)}</h3><small>Chat Code <span class="cite">${esc(j.id)}</span></small></div>
      <span class="status ${j.status}">${esc(statusLabel(j.status))}</span>
    </div>
    ${flash ? `<p class="msg okmsg">${esc(flash)}</p>` : ''}
    ${decided ? `<div class="decision ${j.status}"><b>${j.status === 'approved' ? 'Approved' : 'Changes requested'}</b> by ${esc(j.approval.teacher)}${j.approval.decided_at ? ' · ' + esc(fmtDate(j.approval.decided_at)) : ''}${j.approval.comment ? `<br>“${esc(j.approval.comment)}”` : ''}</div>` : ''}
    ${!canDecide && !decided ? `<p class="note">${j.status === 'failed' ? 'Generation failed for this study set.' : 'This study set is still being generated. Reload in a moment.'}</p>` : ''}
    ${canDecide && flagged ? `<p class="note err">${flagged} question(s) are unsupported by the material. Remove them before approving.</p>` : ''}
    <div class="rv-tabs">
      <button type="button" data-t="notes" class="${deskTab === 'notes' ? 'on' : ''}">Notes preview</button>
      <button type="button" data-t="quiz" class="${deskTab === 'quiz' ? 'on' : ''}">Quiz preview</button>
    </div>
    <div class="rv-body" id="rvBody"></div>
    ${canDecide ? `
      <div class="row btns" id="decBtns">
        <button type="button" class="primary" id="decApprove">✓ Approve</button>
        <button type="button" class="danger" id="decReject">Request Changes</button>
      </div>
      <form class="dec-form" id="decForm" hidden>
        <label>Teacher name<input id="decName" maxlength="80" value="${esc(name)}" placeholder="Mr. Kumar" required /></label>
        <label><span id="decLabel">Comment (optional)</span><textarea id="decComment" rows="3" maxlength="2000" placeholder="Note for the student"></textarea></label>
        <div class="row btns"><button class="primary" id="decSubmit"></button><button type="button" id="decBack">Back</button></div>
        <p class="msg err" id="decMsg"></p>
      </form>` : ''}
    <div class="foot">
      <button type="button" id="deskReload">↻ Reload</button>
      <button type="button" id="deskOther">Open another study set</button>
    </div>`;

  const fillBody = () => {
    $('#rvBody').innerHTML = deskTab === 'notes' ? notesHTML(j.notes) : quizHTML(j, canDecide);
    document.querySelectorAll('#rvBody .rm').forEach((b) => (b.onclick = () => removeQ(j.id, b.dataset.id, b)));
  };
  fillBody();
  deskBody.querySelectorAll('.rv-tabs button').forEach((b) => (b.onclick = () => {
    deskTab = b.dataset.t;
    deskBody.querySelectorAll('.rv-tabs button').forEach((x) => x.classList.toggle('on', x === b));
    fillBody();
  }));
  $('#deskReload').onclick = async () => { try { await loadDeskJob(j.id); } catch (err) { renderCodeScreen(err.message); } };
  $('#deskOther').onclick = () => renderCodeScreen();

  if (canDecide) {
    const form = $('#decForm'), btns = $('#decBtns');
    const pick = (mode) => {
      deskMode = mode;
      btns.hidden = true; form.hidden = false;
      $('#decLabel').textContent = mode === 'approve' ? 'Comment (optional)' : 'Comment (required — what should change?)';
      $('#decComment').required = mode === 'reject';
      $('#decSubmit').textContent = mode === 'approve' ? '✓ Confirm approval & store via n8n' : 'Send change request';
      $('#decName').focus();
    };
    $('#decApprove').onclick = () => pick('approve');
    $('#decReject').onclick = () => pick('reject');
    $('#decBack').onclick = () => { form.hidden = true; btns.hidden = false; $('#decMsg').textContent = ''; };
    form.onsubmit = (e) => { e.preventDefault(); submitDecision(j); };
  }
}

async function removeQ(code, qid, btn) {
  btn.disabled = true;
  try {
    const r = await fetch(`/api/jobs/${code}/quiz`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Chat-Code': code },
      body: JSON.stringify({ remove_ids: [qid] }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || 'Could not remove question');
    await loadDeskJob(code);
    if (current === code) refresh();
  } catch (err) { alert(err.message); btn.disabled = false; }
}

async function submitDecision(j) {
  const kind = deskMode === 'approve' ? 'approve' : 'reject';
  const teacher = $('#decName').value.trim(), comment = $('#decComment').value.trim();
  const msg = $('#decMsg'), btn = $('#decSubmit');
  msg.className = 'msg err';
  if (!teacher) { msg.textContent = 'Please enter your name.'; return; }
  if (kind === 'reject' && !comment) { msg.textContent = 'Please explain the changes you want.'; return; }
  btn.disabled = true; const label = btn.textContent; btn.textContent = kind === 'approve' ? 'Storing via n8n…' : 'Sending…';
  try {
    const r = await fetch(`/api/jobs/${j.id}/${kind}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Chat-Code': j.id },
      body: JSON.stringify({ teacher, comment }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Request failed');
    try { localStorage.setItem('sa_teacher', teacher); } catch (_) {}
    const fresh = await (await fetch(`/api/teacher/open/${j.id}`)).json();
    renderReview(fresh, kind === 'approve' ? '✓ Approved and stored. The student has been notified.' : '✓ Change request sent. The student has been notified.');
    lastShelf = ''; loadShelf(); loadNotifs();
    if (current === j.id) refresh();
  } catch (err) {
    msg.textContent = '✗ ' + err.message;
    btn.disabled = false; btn.textContent = label;
  }
}

// ---------- notification bell ----------
let notifItems = [], lastNotifId = null;
const panel = $('#notifPanel');

async function loadNotifs() {
  try {
    const d = await (await fetch('/api/notifications')).json();
    notifItems = d.items;
    const c = $('#bellCount');
    c.textContent = d.unread > 99 ? '99+' : d.unread;
    c.hidden = d.unread === 0;
    const newest = d.items.length ? d.items[0].id : 0;
    if (lastNotifId !== null && newest !== lastNotifId) {   // a decision arrived: refresh the open study set / shelf
      lastShelf = '';
      if (current) refresh(); else loadShelf();
    }
    lastNotifId = newest;
    if (!panel.hidden) renderNotifs(false);
  } catch (_) { /* ignore transient errors */ }
}

function renderNotifs() {
  $('#notifList').innerHTML = !notifItems.length
    ? '<div class="notif-empty">No notifications yet. Teacher decisions will appear here.</div>'
    : notifItems.map((n) => `<div class="notif ${n.is_read ? '' : 'unread'}" data-job="${esc(n.job_id)}">
        <b>${esc(n.title)}</b><span class="nstat ${esc(n.decision)}">${n.decision === 'approved' ? 'Approved' : 'Changes requested'}</span>
        <p>${n.comment ? esc(n.comment) : '<i>No comment.</i>'}</p>
        <small>Teacher: ${esc(n.teacher)} · ${esc(fmtDate(n.created))} · ${esc(n.job_id)}</small>
      </div>`).join('');
  document.querySelectorAll('.notif').forEach((el) => (el.onclick = async () => {
    const r = await fetch(`/api/jobs/${el.dataset.job}`);
    if (r.ok) { closeNotifs(); openJob(el.dataset.job); }
  }));
}

function closeNotifs() { panel.hidden = true; }

$('#bellBtn').onclick = async (e) => {
  e.stopPropagation();
  if (!panel.hidden) return closeNotifs();
  renderNotifs();
  panel.hidden = false;
  const unreadIds = notifItems.filter((n) => !n.is_read).map((n) => n.id);
  if (unreadIds.length) {                          // mark as read once opened (items stay highlighted until closed)
    $('#bellCount').hidden = true;
    try {
      await fetch('/api/notifications/read', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: unreadIds }) });
      notifItems = notifItems.map((n) => (unreadIds.includes(n.id) ? { ...n, is_read: 1 } : n));
    } catch (_) { loadNotifs(); }
  }
};
document.addEventListener('click', (e) => { if (!panel.hidden && !panel.contains(e.target) && !$('#bellBtn').contains(e.target)) closeNotifs(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeNotifs(); });

// ---------- start ----------
loadShelf();
loadNotifs();
setInterval(loadNotifs, 5000);