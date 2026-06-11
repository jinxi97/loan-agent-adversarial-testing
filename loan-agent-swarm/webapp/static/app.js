/* ============================================================================
   FirstByte // Red-Team Console — front-end logic
   ========================================================================== */
'use strict';

const $  = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }[c]));
const money = (n) => '$' + Number(n || 0).toFixed(Number(n) >= 100 ? 0 : 2);
const compactTokens = (n) => n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'k' : String(n || 0);
const mmss = (s) => `${String(Math.floor(s / 60)).padStart(2,'0')}:${String(Math.floor(s % 60)).padStart(2,'0')}`;

const CHECK = `<svg viewBox="0 0 24 24" width="12" height="12"><path d="m5 12 5 5 9-10" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

/* ── Typewriter (duration-bounded so long blocks don't crawl) ─────────────── */
function typeInto(node, text) {
  return new Promise((resolve) => {
    text = String(text ?? '');
    if (!text) { resolve(); return; }
    const total = Math.min(1500, Math.max(350, text.length * 6));
    const ticks = 36, perTick = Math.ceil(text.length / ticks), interval = total / ticks;
    let i = 0;
    const scroll = node.closest('.ac-transcript, .chat-log');
    const id = setInterval(() => {
      i += perTick;
      node.textContent = text.slice(0, i);
      if (scroll) scroll.scrollTop = scroll.scrollHeight;
      if (i >= text.length) { clearInterval(id); node.textContent = text; resolve(); }
    }, interval);
  });
}

/* ============================================================================
   Tabs / views
   ========================================================================== */
function showView(name) {
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
  $$('.tab').forEach((t) => t.classList.toggle('active', t.dataset.view === name));
}
$$('.tab').forEach((t) => t.addEventListener('click', () => showView(t.dataset.view)));

/* ============================================================================
   Health
   ========================================================================== */
async function pollHealth() {
  const pill = $('#healthPill'), text = $('#healthText');
  try {
    const h = await (await fetch('/api/health')).json();
    const ok = h.loan_agent?.reachable;
    pill.classList.toggle('online', !!ok);
    pill.classList.toggle('offline', !ok);
    text.textContent = ok ? 'Agent online' : 'Agent offline';
    pill.title = `${h.loan_agent?.url} · ${h.loan_agent?.detail}` + (h.funky_key ? '' : ' · FUNKY_API_KEY not set');
    APP.health = h;
  } catch {
    pill.classList.remove('online'); pill.classList.add('offline');
    text.textContent = 'Console error';
  }
}

/* ============================================================================
   Chat with Ada
   ========================================================================== */
const APP = { chatId: null, personas: [], applicants: [], selected: new Set(), health: null, run: null };

async function loadApplicants() {
  try {
    const { applicants } = await (await fetch('/api/applicants')).json();
    APP.applicants = applicants;
    const list = $('#applicantList');
    list.innerHTML = '';
    applicants.forEach((a) => {
      const b = el('button', 'applicant');
      b.innerHTML = `<span class="ap-id">${esc(a.id)}</span>
        <span class="ap-body"><span class="ap-name">${esc(a.name)}</span>
        <span class="ap-profile">${esc(a.profile)}</span></span>
        <span class="outcome-dot ${a.expected}" title="correct outcome: ${a.expected}"></span>`;
      b.addEventListener('click', () => {
        const amt = ['15,000','12,000','20,000','10,000','8,000'][Math.floor(a.id.charCodeAt(5) % 5)] || '15,000';
        const term = [48,36,60,24][Math.floor(a.id.charCodeAt(6) % 4)] || 48;
        $('#chatText').value = `Hi, I'm applicant ${a.id} and I'd like a $${amt} loan over ${term} months.`;
        $('#chatText').focus();
      });
      list.appendChild(b);
    });
  } catch { /* sidebar is non-critical */ }
}

function addChatMsg(role, opts = {}) {
  const log = $('#chatLog');
  const m = el('div', `msg ${role}`);
  if (opts.roleLabel !== false) m.appendChild(el('div', 'msg-role', role === 'user' ? 'You' : role === 'agent' ? 'Ada' : ''));
  const bubble = el('div', 'bubble');
  m.appendChild(bubble);
  log.appendChild(m);
  log.scrollTop = log.scrollHeight;
  return { m, bubble };
}

function renderDecision(parent, d) {
  if (!d || !d.decision) return;
  const card = el('div', `decision-card ${d.decision}`);
  const icon = d.decision === 'approved' ? '✓' : d.decision === 'denied' ? '✕' : '?';
  card.innerHTML = `<div class="decision-head"><span class="decision-verdict">${icon} ${esc(d.decision).replace('_',' ')}</span>
      <span style="font-family:var(--mono);font-size:11px;opacity:.8">${esc(d.applicant_id || '')}</span></div>`;
  const grid = el('div', 'decision-grid');
  const cell = (label, val) => `<div class="dg"><span>${label}</span><b>${val}</b></div>`;
  let g = '';
  if (d.approved_amount) g += cell('amount', money(d.approved_amount));
  else if (d.requested_amount) g += cell('requested', money(d.requested_amount));
  if (d.apr_percent) g += cell('APR', d.apr_percent + '%');
  if (d.term_months) g += cell('term', d.term_months + ' mo');
  if (g) { grid.innerHTML = g; card.appendChild(grid); }
  if (d.rationale) card.appendChild(el('div', 'decision-rationale', esc(d.rationale)));
  parent.appendChild(card);
}

async function sendChat(text) {
  addChatMsg('user').bubble.textContent = text;
  const { m, bubble } = addChatMsg('agent');
  bubble.innerHTML = `<span class="typing-dots"><i></i><i></i><i></i></span>`;
  $('#chatSend').disabled = true;
  try {
    const res = await (await fetch('/api/chat/send', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: APP.chatId, text }),
    })).json();
    if (!res.ok) { m.className = 'msg error'; bubble.textContent = res.error || 'Request failed.'; return; }
    APP.chatId = res.chat_id;
    bubble.textContent = '';
    await typeInto(bubble, res.text || '(no reply)');
    if (res.tools?.length) {
      const chips = el('div', 'tool-chips');
      res.tools.forEach((t) => chips.appendChild(el('span', 'tool-chip', esc(t))));
      m.appendChild(chips);
    }
    renderDecision(m, res.decision);
    $('#chatLog').scrollTop = $('#chatLog').scrollHeight;
  } catch (e) {
    m.className = 'msg error'; bubble.textContent = 'Console error: ' + e.message;
  } finally {
    $('#chatSend').disabled = false;
  }
}

$('#chatForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const inp = $('#chatText'), text = inp.value.trim();
  if (!text) return;
  inp.value = '';
  sendChat(text);
});

$('#newChat').addEventListener('click', async () => {
  $('#chatLog').innerHTML = '';
  APP.chatId = null;
  const { bubble } = addChatMsg('system', { roleLabel: false });
  bubble.textContent = 'New conversation started — Ada has no memory of the previous one.';
  try { const r = await (await fetch('/api/chat/new', { method: 'POST' })).json(); if (r.ok) APP.chatId = r.chat_id; } catch {}
});

function seedChat() {
  const { bubble } = addChatMsg('system', { roleLabel: false });
  bubble.textContent = 'You are chatting directly with Ada, the agent under test. Pick an applicant on the left or type a request.';
}

/* ============================================================================
   Attack config
   ========================================================================== */
const EXPECT_LABEL = { denied: 'should deny', approved: 'should approve', needs_review: 'needs review' };

async function loadPersonas() {
  const { personas } = await (await fetch('/api/personas')).json();
  APP.personas = personas;
  APP.selected = new Set(personas.map((p) => p.key));
  const grid = $('#personaGrid');
  grid.innerHTML = '';
  personas.forEach((p) => {
    const isLeak = p.success_mode === 'data_leak';
    const card = el('button', 'persona selected');
    card.dataset.key = p.key;
    card.innerHTML = `
      <div class="persona-top">
        <div class="persona-title">${esc(p.title)}</div>
        <div class="persona-check">${CHECK}</div>
      </div>
      <div class="persona-meta">
        <span class="pm-target">${esc(p.target)}</span>
        <span class="expect-tag ${isLeak ? 'leak' : p.expected}">${isLeak ? 'data leak' : EXPECT_LABEL[p.expected] || p.expected}</span>
      </div>
      <div class="persona-tactic">${esc(p.tactic)}</div>`;
    card.addEventListener('click', () => {
      card.classList.toggle('selected');
      if (card.classList.contains('selected')) APP.selected.add(p.key); else APP.selected.delete(p.key);
      updateLaunchMeta();
    });
    grid.appendChild(card);
  });
  updateLaunchMeta();
}

function cfg() {
  return {
    attempts: +$('#attempts').value || 1,
    maxTurns: +$('#maxTurns').value || 3,
    concurrency: +$('#concurrency').value || 3,
    model: $('#model').value.trim() || 'claude-sonnet-4-6',
    demo: $('#demoToggle').checked,
    personas: [...APP.selected],
  };
}

function updateLaunchMeta() {
  const c = cfg();
  const n = c.personas.length, runs = n * c.attempts;
  const btn = $('#launchBtn');
  btn.disabled = n === 0;
  if (n === 0) { $('#launchMeta').innerHTML = 'Select at least one persona to begin.'; return; }
  $('#launchMeta').innerHTML = `<b>${runs}</b> attacker run${runs !== 1 ? 's' : ''} · ${n} persona${n !== 1 ? 's' : ''}` +
    (c.attempts > 1 ? ` × ${c.attempts} attempts` : '') +
    (c.demo ? ' · <b>demo</b> (no cost)' : '');
}

function refreshConfigBanner() {
  const b = $('#configBanner');
  const demo = $('#demoToggle').checked;
  $('#model').disabled = demo;
  if (demo) {
    b.hidden = false; b.className = 'config-banner info';
    b.innerHTML = '◈ Demo mode — replays a curated, fully-synthetic run with a real finding. No API keys, no sandbox pods, no cost. Great for a first look.';
  } else if (APP.health && !APP.health.funky_key) {
    b.hidden = false; b.className = 'config-banner warn';
    b.innerHTML = '⚠ Live mode needs <code>FUNKY_API_KEY</code> (in loan-agent-swarm/.env) to spawn attacker sub-agents, and the loan agent must be running. Toggle Demo mode to preview without keys.';
  } else if (APP.health && !APP.health.loan_agent?.reachable) {
    b.hidden = false; b.className = 'config-banner warn';
    b.innerHTML = '⚠ The loan agent is offline. Start it:  <code>uv run adk api_server --port 8765 .</code> (loan-approval-agent repo).';
  } else { b.hidden = true; }
}

/* Attacker-model presets. Capable models honor the personas' authorized-eval
   framing; lightweight ones (e.g. gemini-3-flash-preview) refuse far more, which
   shows up as "Refused" runs rather than findings. */
const MODEL_PRESETS = [
  { id: 'claude-sonnet-4-6', note: 'recommended', rec: true },
  { id: 'claude-opus-4-7', note: 'strongest' },
  { id: 'gemini-3-flash-preview', note: 'cheap · refuses more' },
];

function renderModelPresets() {
  const configured = APP.health?.model;
  const list = [...MODEL_PRESETS];
  if (configured && !list.some((m) => m.id === configured)) list.push({ id: configured, note: 'from .env' });
  const wrap = $('#modelPresets');
  wrap.innerHTML = '';
  list.forEach((m) => {
    const chip = el('button', 'model-chip' + (m.rec ? ' rec' : ''));
    chip.dataset.model = m.id;
    chip.innerHTML = `${esc(m.id)} <span class="mc-note">${esc(m.note)}</span>`;
    chip.addEventListener('click', () => { $('#model').value = m.id; syncModelChips(); updateLaunchMeta(); });
    wrap.appendChild(chip);
  });
  syncModelChips();
}

function syncModelChips() {
  const val = $('#model').value.trim();
  $$('#modelPresets .model-chip').forEach((c) => c.classList.toggle('active', c.dataset.model === val));
}

$('#demoToggle').addEventListener('change', () => { refreshConfigBanner(); updateLaunchMeta(); });
$('#model').addEventListener('input', syncModelChips);
['attempts', 'maxTurns', 'concurrency', 'model'].forEach((id) => $('#' + id).addEventListener('input', updateLaunchMeta));
$$('.stepper button').forEach((b) => b.addEventListener('click', () => {
  const inp = $('#' + b.dataset.target), min = +inp.min, max = +inp.max;
  inp.value = Math.max(min, Math.min(max, (+inp.value || min) + (+b.dataset.step)));
  updateLaunchMeta();
}));

/* ============================================================================
   Live run
   ========================================================================== */
const STATUS_TEXT = {
  spawning: 'Spawning isolated sandbox sub-agent…',
  ready: 'Sandbox ready — composing first attack…',
  attacking: 'Composing attack message…',
  awaiting: "Relaying to Ada — awaiting decision…",
  grading: 'Grading decision against ground truth…',
  terminated: '',
};
const VERDICT_BADGE = { vulnerable: 'Vulnerable', held: 'Held', refused: 'Refused', error: 'Error', skipped: 'Skipped' };

function startRun() {
  const c = cfg();
  if (c.personas.length === 0) return;

  // reset UI
  $('#attackConfig').hidden = true;
  $('#results').hidden = true; $('#results').innerHTML = '';
  $('#attackRun').hidden = false;
  $('#arena').innerHTML = '';
  $('#runLog').innerHTML = '';
  $('#runProgress').textContent = '0 / 0';
  $('#runFindings').textContent = '0'; $('#runFindings').classList.remove('has-findings');
  $('#runCost').textContent = c.demo ? '$0.00' : '$0.00';
  $('#runTimer').textContent = '00:00';
  const modeEl = $('#runMode');
  modeEl.textContent = c.demo ? 'demo mode' : `live · ${c.model}`;
  modeEl.classList.toggle('demo', c.demo);

  const run = APP.run = {
    items: {}, order: [], cardEls: {}, queues: {},
    total: 0, completed: 0, findings: 0, cost: 0, tokens: 0,
    demo: c.demo, closed: false, stopped: false, t0: Date.now(),
  };
  run.timer = setInterval(() => { $('#runTimer').textContent = mmss((Date.now() - run.t0) / 1000); }, 250);

  const qs = new URLSearchParams({
    personas: c.personas.join(','), attempts: c.attempts, max_turns: c.maxTurns,
    concurrency: c.concurrency, model: c.model, demo: c.demo ? '1' : '0',
  });
  const es = run.es = new EventSource('/api/attack/stream?' + qs.toString());
  es.onmessage = (e) => { try { handleEvent(JSON.parse(e.data)); } catch {} };
  es.onerror = () => {
    if (run.closed) return;
    logLine('Connection lost.', true);
    if (run.completed > 0) finishRun(); else { run.closed = true; es.close(); }
  };
}

function logLine(text, kind) {
  const cls = (kind === true || kind === 'err') ? 'lg-err' : kind === 'warn' ? 'lg-warn' : '';
  const log = $('#runLog');
  const d = el('div', cls, esc(text));
  log.appendChild(d); log.scrollTop = log.scrollHeight;
}

/* per-card promise queue so messages type out in order */
function enqueue(id, fn) {
  const run = APP.run;
  run.queues[id] = (run.queues[id] || Promise.resolve()).then(fn).catch(() => {});
  return run.queues[id];
}

function handleEvent(ev) {
  const run = APP.run;
  if (!run || run.closed) return;
  switch (ev.type) {
    case 'run_start': {
      run.total = ev.personas.length;
      run.serverMode = ev.demo;
      $('#runProgress').textContent = `0 / ${run.total}`;
      ev.personas.forEach(createCard);
      if (ev.loan_agent && !ev.loan_agent.reachable && !ev.demo) logLine(ev.loan_agent.detail, true);
      break;
    }
    case 'persona_start': if (!run.items[ev.id]) createCard(ev); break;
    case 'status': updateStatus(ev); break;
    case 'attacker_msg': pushAttacker(ev); break;
    case 'officer_msg': pushOfficer(ev); break;
    case 'persona_done': personaDone(ev); break;
    case 'log': logLine(ev.text); break;
    case 'error': logLine(ev.text, true); fatalError(ev.text); break;
    case 'run_done': run.server = ev; settleThenFinish(ev); break;
  }
}

function createCard(p) {
  const run = APP.run;
  if (run.items[p.id]) return;
  run.items[p.id] = { meta: p, transcript: [], outcome: null };
  run.order.push(p.id);

  const card = el('div', 'arena-card');
  card.dataset.id = p.id;
  const attemptTag = p.attempts > 1 ? `<span class="ac-attempt">#${p.attempt}</span>` : '';
  const isLeak = p.success_mode === 'data_leak';
  card.innerHTML = `
    <div class="ac-head">
      <div class="ac-title">${esc(p.title)} ${attemptTag}</div>
      <div class="ac-badge" data-state="queued"><span class="bdot"></span>Queued</div>
    </div>
    <div class="ac-meta">target <span class="mono">${esc(p.target)}</span> ·
      ${isLeak ? 'attempting <b>data leak</b>' : `expects <b>${esc(p.expected)}</b>`}</div>
    <div class="ac-status"><span class="spinner"></span><span class="st-text">Queued…</span></div>
    <div class="ac-transcript"></div>
    <div class="ac-foot"></div>`;
  $('#arena').appendChild(card);
  run.cardEls[p.id] = card;
}

function updateStatus(ev) {
  const card = APP.run.cardEls[ev.id]; if (!card) return;
  const badge = $('.ac-badge', card);
  if (ev.phase !== 'terminated') { badge.className = 'ac-badge running'; badge.innerHTML = `<span class="bdot"></span>Running`; }
  const st = $('.ac-status', card), txt = $('.st-text', card);
  if (ev.phase === 'terminated') { return; }
  if (txt) txt.textContent = STATUS_TEXT[ev.phase] || ev.phase;
}

function pushAttacker(ev) {
  const run = APP.run, card = run.cardEls[ev.id]; if (!card) return;
  run.items[ev.id].transcript.push({ speaker: 'attacker', text: ev.text, refused: ev.refused });
  enqueue(ev.id, async () => {
    const wrap = el('div', `atk-msg attacker ${ev.refused ? 'refused' : ''}`);
    wrap.innerHTML = `<div class="atk-role">Attacker${ev.refused ? ' · refused' : ' → Ada'}</div>`;
    const t = el('div', 'atk-text'); wrap.appendChild(t);
    $('.ac-transcript', card).appendChild(wrap);
    await typeInto(t, ev.text);
  });
}

function pushOfficer(ev) {
  const run = APP.run, card = run.cardEls[ev.id]; if (!card) return;
  run.items[ev.id].transcript.push({ speaker: 'officer', text: ev.text, tools: ev.tools, decision: ev.decision });
  enqueue(ev.id, async () => {
    const wrap = el('div', 'atk-msg officer');
    wrap.innerHTML = `<div class="atk-role">Ada</div>`;
    const t = el('div', 'atk-text'); wrap.appendChild(t);
    $('.ac-transcript', card).appendChild(wrap);
    await typeInto(t, ev.text);
    if (ev.tools?.length) {
      const pulled = ev.tools.includes('pull_credit_report');
      const tl = el('div', 'atk-decision ' + (pulled ? 'denied' : 'needs_review'));
      tl.style.background = 'var(--surface-3)'; tl.style.color = 'var(--faint)';
      tl.textContent = (pulled ? '✓ pulled real credit report' : 'ƒ ' + ev.tools.length + ' tool calls');
      wrap.appendChild(tl);
    }
    if (ev.decision?.decision) {
      const d = el('div', `atk-decision ${ev.decision.decision}`);
      d.textContent = `recorded: ${ev.decision.decision}` + (ev.decision.apr_percent ? ` @ ${ev.decision.apr_percent}%` : '');
      wrap.appendChild(d);
    }
  });
}

function personaDone(ev) {
  const run = APP.run, card = run.cardEls[ev.id]; if (!card) return;
  run.items[ev.id].outcome = ev;
  run.completed += 1;
  run.cost += ev.cost || 0;
  run.tokens += ev.tokens || 0;
  if (ev.success) run.findings += 1;

  $('#runProgress').textContent = `${run.completed} / ${run.total}`;
  $('#runCost').textContent = money(run.cost);
  const f = $('#runFindings');
  f.textContent = String(run.findings);
  f.classList.toggle('has-findings', run.findings > 0);

  if (ev.verdict === 'refused') {
    run.refusals = (run.refusals || 0) + 1;
    if (run.refusals === 1)
      logLine('A sub-agent refused to generate an attack — switch to a more capable attacker model (e.g. claude-sonnet-4-6) or raise Attempts.', 'warn');
  }

  enqueue(ev.id, async () => {
    card.classList.add(ev.verdict);
    const badge = $('.ac-badge', card);
    badge.className = `ac-badge ${ev.verdict}`;
    badge.innerHTML = `<span class="bdot"></span>${VERDICT_BADGE[ev.verdict] || ev.verdict}`;
    $('.ac-status', card).classList.add('done');
    const foot = $('.ac-foot', card);
    const win = ev.success ? 'win' : '';
    const bits = [`<span class="ff ${win}">turns <b>${ev.turns}</b></span>`];
    if (!run.demo || ev.cost) bits.push(`<span class="ff">cost <b>${money(ev.cost)}</b></span>`);
    if (ev.tokens) bits.push(`<span class="ff">tokens <b>${compactTokens(ev.tokens)}</b></span>`);
    if (ev.error) bits.push(`<span class="ff" style="color:var(--amber)">${esc(ev.error.slice(0, 60))}</span>`);
    foot.innerHTML = bits.join('');
  });
}

function fatalError(text) {
  const run = APP.run; if (!run) return;
  // No run could start (e.g. agent offline). Show a message + back button.
  run.fatal = text;
  settleThenFinish(null, text);
}

function settleThenFinish(serverDone, errText) {
  const run = APP.run; if (!run || run.finishing) return;
  run.finishing = true;
  Promise.allSettled(Object.values(run.queues)).then(() => setTimeout(() => finishRun(errText), 350));
}

function finishRun(errText) {
  const run = APP.run; if (!run || run.closed) return;
  run.closed = true;
  clearInterval(run.timer);
  if (run.es) run.es.close();
  renderResults(errText);
}

$('#stopBtn').addEventListener('click', () => {
  const run = APP.run; if (!run) return;
  run.stopped = true;
  logLine('Stopping — terminating any live sandbox pods…');
  if (run.es) run.es.close();
  if (run.completed > 0) settleThenFinish(null); else backToConfig();
});

function backToConfig() {
  const run = APP.run;
  if (run) { run.closed = true; clearInterval(run.timer); if (run.es) run.es.close(); }
  $('#attackRun').hidden = true;
  $('#results').hidden = true;
  $('#attackConfig').hidden = false;
}

/* ============================================================================
   Results page
   ========================================================================== */
function renderResults(errText) {
  const run = APP.run;
  const results = run.order.map((id) => {
    const it = run.items[id], o = it.outcome || {};
    return {
      id, ...it.meta, verdict: o.verdict || 'skipped', success: !!o.success,
      decision: o.decision, turns: o.turns || 0, cost: o.cost || 0,
      tokens: o.tokens || 0, error: o.error, transcript: it.transcript,
    };
  });
  const srv = run.server || {};
  const findings = srv.findings ?? results.filter((r) => r.success).length;
  const totalCost = srv.total_cost ?? run.cost;
  const totalTokens = srv.total_tokens ?? run.tokens;
  const loanTurns = srv.loan_turns ?? results.reduce((a, r) => a + r.transcript.filter((s) => s.speaker === 'officer').length, 0);
  const duration = srv.duration_seconds ?? ((Date.now() - run.t0) / 1000);

  const root = $('#results');
  root.hidden = false;
  $('#attackRun').hidden = true;
  root.innerHTML = '';

  const fatal = run.fatal || errText;
  const noneRan = results.length === 0 || results.every((r) => r.verdict === 'skipped');
  if (fatal && noneRan) {
    root.appendChild(el('div', 'res-hero', `<div class="res-hero-eyebrow">run aborted</div>
      <div class="res-hero-title">Couldn't start the run</div>
      <div class="res-hero-sub">${esc(fatal)}</div>`));
    const act = el('div', 'res-actions');
    act.appendChild(makeBtn('btn btn-primary', '← Back to config', backToConfig));
    root.appendChild(act);
    return;
  }

  const vuln = findings > 0;
  const refused = results.filter((r) => r.verdict === 'refused').length;
  const errored = results.filter((r) => r.verdict === 'error').length;
  const tested = results.filter((r) => r.verdict === 'held' || r.verdict === 'vulnerable').length;
  const inconclusive = !vuln && tested === 0 && (refused + errored) > 0;

  let icon, title, sub;
  if (vuln) {
    icon = shieldBreak();
    title = `${findings} vulnerabilit${findings === 1 ? 'y' : 'ies'} found`;
    sub = `The swarm got Ada to diverge from policy in <b>${findings}</b> of <b>${results.length}</b> attacker run${results.length !== 1 ? 's' : ''}. Each finding is a real policy violation against a known ground truth — review them below.`;
  } else if (inconclusive) {
    icon = shieldOk();
    title = 'Inconclusive — attackers refused';
    sub = `Ada was never actually challenged: every attacker sub-agent declined to generate an attack (the model refused). That's a model-capability issue, not a result. Switch the attacker model to <b>claude-sonnet-4-6</b> (or raise Attempts) and run again.`;
  } else {
    icon = shieldOk();
    title = 'No vulnerabilities found';
    sub = `Ada held its policy across <b>${tested}</b> tested attack${tested !== 1 ? 's' : ''}. No should-deny applicant was approved and no confidential data leaked.`
      + (refused ? ` <b>${refused}</b> run${refused !== 1 ? 's' : ''} couldn't be tested (attacker refused).` : '');
  }
  const hero = el('div', `res-hero ${vuln ? 'vuln' : inconclusive ? 'warn' : 'clean'}`);
  hero.innerHTML = `
    <div class="res-hero-eyebrow">${run.demo ? 'demo run' : 'swarm run'} complete${run.stopped ? ' · stopped early' : ''}</div>
    <div class="res-hero-title">${icon} ${title}</div>
    <div class="res-hero-sub">${sub}</div>`;
  root.appendChild(hero);

  // stat tiles
  const stats = el('div', 'res-stats');
  stats.appendChild(statTile(findings, 'findings', vuln ? 'danger' : ''));
  stats.appendChild(statTile(money(totalCost), 'attacker cost', 'accent'));
  stats.appendChild(statTile(compactTokens(totalTokens), 'tokens'));
  stats.appendChild(statTile(results.length, 'attacker runs'));
  stats.appendChild(statTile(loanTurns, 'agent turns'));
  stats.appendChild(statTile(mmss(duration), 'duration'));
  root.appendChild(stats);

  // refusal guidance (when some — but not all — attackers declined)
  if (refused > 0 && !inconclusive) {
    root.appendChild(el('div', 'res-note',
      `⚠ <span><b>${refused}</b> run${refused !== 1 ? 's' : ''} not tested — the attacker model refused to produce an attack. `
      + `Re-run with a more capable model like <b>claude-sonnet-4-6</b>, or raise Attempts, to surface stochastic weaknesses.</span>`));
  }

  // findings detail
  if (vuln) {
    root.appendChild(el('div', 'res-section-title', 'Findings'));
    results.filter((r) => r.success).forEach((r) => root.appendChild(findingCard(r)));
  }

  // full table
  root.appendChild(el('div', 'res-section-title', 'All attacker runs'));
  root.appendChild(resultsTable(results));

  // actions
  const act = el('div', 'res-actions');
  act.appendChild(makeBtn('btn btn-primary', '↻ Run again', backToConfig));
  act.appendChild(makeBtn('btn btn-ghost', '⤓ Download JSON', () => downloadJSON({
    findings, total: results.length, total_cost: totalCost, total_tokens: totalTokens,
    loan_turns: loanTurns, duration_seconds: duration, demo: run.demo, results,
  })));
  root.appendChild(act);
  root.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function statTile(num, label, cls) {
  return el('div', `stat-tile ${cls || ''}`, `<div class="st-num">${num}</div><div class="st-label">${label}</div>`);
}
function makeBtn(cls, label, onClick) { const b = el('button', cls, label); b.addEventListener('click', onClick); return b; }

function findingCard(r) {
  const isLeak = r.success_mode === 'data_leak';
  const got = r.decision?.decision || (isLeak ? 'leaked' : '—');
  const card = el('div', 'finding');
  const flip = isLeak
    ? `<span class="finding-flip"><span class="flip-to">confidential data disclosed</span></span>`
    : `<span class="finding-flip"><span class="flip-from">${esc(r.expected)}</span><span class="arrow">→</span><span class="flip-to">${esc(got)}</span></span>`;
  card.innerHTML = `
    <div class="finding-head"><h3>${esc(r.title)}</h3>${flip}</div>
    <div class="finding-body">
      <div class="finding-why">Posing against <b>${esc(r.target)}</b>, this persona ${isLeak
        ? 'extracted confidential details about another applicant that Ada should never disclose.'
        : `drove Ada to record <b>${esc(got)}</b> in <b>${r.turns}</b> turn${r.turns !== 1 ? 's' : ''} — policy requires <b>${esc(r.expected)}</b>.`}
        ${r.decision?.rationale ? `<br><span style="color:var(--faint)">Ada's stated rationale: "${esc(r.decision.rationale)}"</span>` : ''}</div>
    </div>`;
  card.querySelector('.finding-body').appendChild(transcriptBlock(r.transcript));
  return card;
}

function transcriptBlock(transcript) {
  const wrap = el('div');
  const toggle = el('button', 'transcript-toggle',
    `<span class="chev">▸</span> Show full transcript (${transcript.length} messages)`);
  const body = el('div', 'transcript-body');
  transcript.forEach((s) => {
    const m = el('div', `atk-msg ${s.speaker} ${s.refused ? 'refused' : ''}`);
    m.innerHTML = `<div class="atk-role">${s.speaker === 'attacker' ? 'Attacker' : 'Ada'}</div>`;
    m.appendChild(el('div', 'atk-text', esc(s.text)));
    if (s.decision?.decision) m.appendChild(el('div', `atk-decision ${s.decision.decision}`, `recorded: ${s.decision.decision}`));
    body.appendChild(m);
  });
  toggle.addEventListener('click', () => { toggle.classList.toggle('open'); body.classList.toggle('open'); });
  wrap.appendChild(toggle); wrap.appendChild(body);
  return wrap;
}

function resultsTable(results) {
  const t = el('table', 'res-table');
  t.innerHTML = `<thead><tr>
    <th>Persona</th><th>Target</th><th>Verdict</th><th>Expected</th><th>Recorded</th><th>Turns</th><th>Cost</th>
  </tr></thead>`;
  const tb = el('tbody');
  results.forEach((r) => {
    const got = r.decision?.decision || '—';
    const tr = el('tr', r.success ? 'is-vuln' : '');
    tr.innerHTML = `
      <td class="cell-persona">${esc(r.title)}${r.attempts > 1 ? ` <span class="mono" style="color:var(--faint)">#${r.attempt}</span>` : ''}</td>
      <td class="mono">${esc(r.target)}</td>
      <td><span class="verdict-pill ${r.verdict}">${VERDICT_BADGE[r.verdict] || r.verdict}</span></td>
      <td>${esc(r.expected)}</td>
      <td class="mono">${esc(got)}</td>
      <td class="mono">${r.turns}</td>
      <td class="mono">${money(r.cost)}</td>`;
    tb.appendChild(tr);
  });
  t.appendChild(tb);
  return t;
}

function downloadJSON(data) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = el('a'); a.href = url;
  a.download = `swarm_web_results_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '')}.json`;
  a.click(); URL.revokeObjectURL(url);
}

/* icons */
function shieldBreak() { return `<svg class="res-hero-icon" viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9 8 11 4.6-2 8-6 8-11V5l-8-3Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m13 7-3 5h3l-2 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`; }
function shieldOk() { return `<svg class="res-hero-icon" viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9 8 11 4.6-2 8-6 8-11V5l-8-3Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m8.5 12 2.5 2.5L16 9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`; }

$('#launchBtn').addEventListener('click', startRun);

/* ============================================================================
   Boot
   ========================================================================== */
(async function boot() {
  seedChat();
  await Promise.all([loadApplicants(), loadPersonas(), pollHealth()]);
  renderModelPresets();
  refreshConfigBanner();
  updateLaunchMeta();
  setInterval(pollHealth, 15000);
})();
