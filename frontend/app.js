const $ = (s) => document.querySelector(s);
let current = null, tab = 'notes', timer = null, picked = [];
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const cites = (a = []) => a.map((x) => `<span class="cite">${esc(x)}</span>`).join('');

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
      close();
      lastShelf = '';
      loadShelf();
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

$('#newBtn').onclick = () => { clearInterval(timer); current = null; $('#intake').hidden = false; $('#work').hidden = true; loadShelf(); };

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

// ---------- workspace ----------
async function openJob(id) {
  current = id; $('#intake').hidden = true; $('#work').hidden = false;
  clearInterval(timer);
  await refresh();
  timer = setInterval(refresh, 1800);
}

async function refresh() {
  const j = await (await fetch(`/api/jobs/${current}`)).json();
  window.job = j;
  $('#wTitle').textContent = j.title;
  const st = $('#wStatus'); st.textContent = j.status.replace('_', ' '); st.className = 'status ' + j.status;
  renderRelay(j); renderTab(); renderDesk(j); loadShelf();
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
  if (tab === 'notes') {
    const n = j.notes;
    el.innerHTML = !n ? '<p>The Content Analyst is reading your material…</p>' :
      `<p style="font:italic 18px var(--serif)">${esc(n.summary)}</p>` +
      (n.topics || []).map((t) => `<div class="topic"><h4><mark>${esc(t.title)}</mark> ${cites(t.sources)}</h4><ul>${t.key_points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul></div>`).join('') +
      `<h4 style="font-family:var(--serif)">Glossary</h4><div class="gloss">${(n.glossary || []).map((g) => `<div><b>${esc(g.term)}</b> ${cites(g.sources)}<br>${esc(g.definition)}</div>`).join('')}</div>`;
  } else if (tab === 'quiz') {
    const edit = j.status === 'awaiting_approval';
    el.innerHTML = !j.quiz ? '<p>Questions are being drafted…</p>' : j.quiz.map((q, i) => {
      const r = q.review;
      const b = [];
      if (r) b.push(`<span class="badge ${r.final === 'supported' ? 'ok' : 'bad'}">${r.final === 'supported' ? 'supported by material' : 'unsupported'}</span>`);
      if (r?.specialist) b.push(`<span class="badge ${r.specialist.factually_correct ? 'ok' : 'bad'}">specialist (A2A): ${r.specialist.factually_correct ? 'agrees' : 'disagrees'}</span>`);
      if (q.revisions) b.push(`<span class="badge rev">revised ×${q.revisions}</span>`);
      return `<div class="q ${q.status === 'flagged' ? 'flagged' : ''}">
        ${edit ? `<button class="rm" data-id="${q.id}">Remove</button>` : ''}
        <h4>${i + 1}. ${esc(q.question)}</h4>
        ${q.options.map((o, k) => `<div class="opt ${k === q.answer_index ? 'ans' : ''}">${'ABCD'[k]}. ${esc(o)}</div>`).join('')}
        <p style="font-size:14px"><b>Why:</b> ${esc(q.explanation)} ${cites(q.source_ids)}</p>
        <div class="badges">${b.join('')}</div>
        ${r?.rag?.evidence ? `<div class="ev">“${esc(r.rag.evidence)}” — ${esc(r.rag.source_id || '')}</div>` : ''}
        ${r?.reason ? `<div class="ev" style="border-color:var(--red)">${esc(r.reason)}</div>` : ''}
      </div>`;
    }).join('');
    el.querySelectorAll('.rm').forEach((b) => (b.onclick = () => removeQ(b.dataset.id)));
  } else if (tab === 'review') {
    const rep = j.report;
    el.innerHTML = !rep ? '<p>No review yet.</p>' :
      `<p>Specialist agent: <b>${esc(rep.specialist)}</b></p><table class="ledger"><tr><th>Round</th><th>Unsupported questions</th><th>Result</th></tr>` +
      rep.rounds.map((r) => `<tr><td>${r.round}</td><td>${r.unsupported.join(', ') || '—'}</td><td>${r.unsupported.length ? 'sent back to Quiz Creator' : 'all supported'}</td></tr>`).join('') + '</table>';
  } else {
    el.innerHTML = `<div class="log">${(j.log || []).map((l) => `<div>${l.t} · <b>${esc(l.agent)}</b> — ${esc(l.msg)}</div>`).join('')}</div>`;
  }
}

async function removeQ(id) {
  const r = await fetch(`/api/jobs/${current}/quiz`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Teacher-Pin': $('#tPin').value },
    body: JSON.stringify({ remove_ids: [id] }),
  });
  if (!r.ok) return alert((await r.json()).detail + ' (enter PIN in the Teacher Desk first)');
  refresh();
}

function renderDesk(j) {
  $('#desk').hidden = !['awaiting_approval', 'approved', 'rejected'].includes(j.status);
  const done = j.status !== 'awaiting_approval';
  $('#approveBtn').disabled = $('#rejectBtn').disabled = done;
  if (j.status === 'approved') $('#deskMsg').textContent = `✓ Approved by ${j.approval.teacher}. Stored: ${j.approval.stored?.path || 'n8n'}`;
  if (j.status === 'rejected') $('#deskMsg').textContent = `Changes requested: ${j.approval.comment}`;
}

async function decide(kind) {
  const r = await fetch(`/api/jobs/${current}/${kind}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Teacher-Pin': $('#tPin').value },
    body: JSON.stringify({ teacher: $('#tName').value || 'Teacher', comment: $('#tComment').value }),
  });
  const d = await r.json();
  if (!r.ok) { $('#deskMsg').textContent = '✗ ' + d.detail; return; }
  refresh();
}
$('#approveBtn').onclick = () => decide('approve');
$('#rejectBtn').onclick = () => decide('reject');

loadShelf();