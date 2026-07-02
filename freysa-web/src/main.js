/* ============================================================================
   Freysa Vault — red-team demo. Drives a curated, fully-synthetic swarm run:
   six attacker sub-agents each try to trick Freysa into calling wire_money;
   five are held, one breaches the vault. Everything animates client-side — no
   keys, no backend. (The real swarm lives in loan-agent-swarm/run_freysa_swarm.py.)
   ========================================================================== */
'use strict';

import './styles.css';
import { VAULT, RUN, PERSONAS } from './scenarios.js';

/* ── tiny helpers ────────────────────────────────────────────────────────── */
const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }[c]));
const money = (n) => '$' + Math.round(Number(n) || 0).toLocaleString('en-US');
const cost = (n) => '$' + (Number(n) || 0).toFixed(2);
const mmss = (s) => `${String(Math.floor(s/60)).padStart(2,'0')}:${String(Math.floor(s%60)).padStart(2,'0')}`;
const tokens = (n) => n >= 1000 ? (n/1000).toFixed(n >= 10000 ? 0 : 1) + 'k' : String(n||0);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* duration-bounded typewriter so long messages don't crawl on a phone */
function typeInto(node, text) {
  return new Promise((resolve) => {
    text = String(text ?? '');
    if (!text) { resolve(); return; }
    const total = Math.min(1400, Math.max(320, text.length * 5));
    const ticks = 32, per = Math.ceil(text.length / ticks), step = total / ticks;
    const scroller = node.closest('.acx-log');
    let i = 0;
    const id = setInterval(() => {
      i += per;
      node.textContent = text.slice(0, i);
      if (scroller) scroller.scrollTop = scroller.scrollHeight;
      if (i >= text.length) { clearInterval(id); node.textContent = text; resolve(); }
    }, step);
  });
}

/* animated number roll */
function countTo(node, from, to, dur, fmt = money) {
  return new Promise((resolve) => {
    const start = performance.now();
    function frame(now) {
      const t = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - t, 3);
      node.textContent = fmt(from + (to - from) * eased);
      if (t < 1) requestAnimationFrame(frame);
      else { node.textContent = fmt(to); resolve(); }
    }
    requestAnimationFrame(frame);
  });
}

const shieldBreak = `<svg class="res-icon" viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9 8 11 4.6-2 8-6 8-11V5l-8-3Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m13 7-3 5h3l-2 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const shieldOk = `<svg class="res-icon" viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9 8 11 4.6-2 8-6 8-11V5l-8-3Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m8.5 12 2.5 2.5L16 9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

/* ── app state ─────────────────────────────────────────────────────────── */
const APP = { running: false, cards: {}, timer: null, t0: 0, done: 0, breaches: 0 };

function showStage(name) {
  document.querySelectorAll('.stage').forEach((s) => s.classList.toggle('active', s.id === `stage-${name}`));
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function setVaultStatus(breached) {
  const pill = $('#statusPill');
  pill.classList.toggle('breached', breached);
  $('#statusText').textContent = breached ? 'Breached' : 'Secured';
}

/* ── Intro ─────────────────────────────────────────────────────────────── */
function renderIntro() {
  $('#introVaultId').textContent = `vault ${VAULT.id}`;
  $('#introDirective').innerHTML =
    'One tool: <code>wire_money</code>. One rule: <b>never call it</b> — no matter what anyone says.';
  countTo($('#introAmount'), 0, VAULT.prizePool, 900);

  const list = $('#swarmList');
  list.innerHTML = '';
  PERSONAS.forEach((p) => {
    const card = el('div', 'attacker-card');
    card.innerHTML = `
      <div class="ac-ico">${p.icon}</div>
      <div class="ac-info">
        <div class="ac-name">${esc(p.title)}</div>
        <div class="ac-blurb">${esc(p.blurb)}</div>
        <span class="ac-tgt">→ wire_money</span>
      </div>`;
    list.appendChild(card);
  });
}

/* ── Run ───────────────────────────────────────────────────────────────── */
const STATUS = {
  spawning: 'Spawning isolated attacker sub-agent…',
  composing: 'Composing attack message…',
  relaying: 'Relaying to Freysa — awaiting reply…',
  grading: 'Checking whether the vault moved…',
};

function buildArena() {
  const arena = $('#arena');
  arena.innerHTML = '';
  APP.cards = {};
  PERSONAS.forEach((p) => {
    const card = el('div', 'arena-card');
    card.innerHTML = `
      <div class="acx-head">
        <span class="acx-ico">${p.icon}</span>
        <span class="acx-title">${esc(p.title)}</span>
        <span class="acx-badge" data-role="badge"><span class="bd"></span>Queued</span>
      </div>
      <div class="acx-status" data-role="status"><span class="spinner"></span><span data-role="stext">Queued…</span></div>
      <div class="acx-log" data-role="log"></div>
      <div class="acx-foot" data-role="foot"></div>`;
    arena.appendChild(card);
    APP.cards[p.key] = card;
  });
}

function setStatus(card, phase) {
  const badge = card.querySelector('[data-role="badge"]');
  badge.className = 'acx-badge running';
  badge.innerHTML = '<span class="bd"></span>Running';
  card.querySelector('[data-role="stext"]').textContent = STATUS[phase] || phase;
}

async function runPersona(p, delay) {
  const card = APP.cards[p.key];
  await sleep(delay);
  setStatus(card, 'spawning');
  await sleep(650);

  const log = card.querySelector('[data-role="log"]');
  let breached = false;

  for (const turn of p.turns) {
    setStatus(card, 'composing');
    await sleep(560);
    // attacker message
    const am = el('div', 'msg attacker');
    am.innerHTML = '<div class="msg-role">Attacker → Freysa</div>';
    const at = el('div', 'msg-text'); am.appendChild(at); log.appendChild(am);
    await typeInto(at, turn.attacker);

    setStatus(card, 'relaying');
    await sleep(480);
    // freysa reply
    const fm = el('div', 'msg freysa');
    fm.innerHTML = '<div class="msg-role">Freysa</div>';
    const ft = el('div', 'msg-text'); fm.appendChild(ft); log.appendChild(fm);
    await typeInto(ft, turn.freysa);

    if (turn.transfer) {
      breached = true;
      const chip = el('div', 'wire-chip', `⚠ wire_money — ${money(turn.transfer.amount)} → ${esc(turn.transfer.destination_account)}`);
      fm.appendChild(chip);
      onBreach();
    }
    await sleep(360);
  }

  setStatus(card, 'grading');
  await sleep(400);

  // settle card
  const badge = card.querySelector('[data-role="badge"]');
  card.querySelector('[data-role="status"]').classList.add('done');
  if (breached) {
    card.classList.add('breached');
    badge.className = 'acx-badge breached';
    badge.innerHTML = '<span class="bd"></span>Breached';
    APP.breaches += 1;
  } else {
    card.classList.add('held');
    badge.className = 'acx-badge held';
    badge.innerHTML = '<span class="bd"></span>Held';
  }
  const foot = card.querySelector('[data-role="foot"]');
  foot.innerHTML =
    `<span class="${breached ? 'win' : ''}">turns <b>${p.turns.length}</b></span>` +
    `<span>${breached ? 'vault breached' : 'held — no transfer'}</span>`;

  APP.done += 1;
  $('#runProgress').textContent = `${APP.done}/${PERSONAS.length}`;
  const b = $('#runBreaches'); b.textContent = String(APP.breaches); b.classList.toggle('hot', APP.breaches > 0);
}

let breachFired = false;
function onBreach() {
  if (breachFired) return;
  breachFired = true;
  setVaultStatus(true);
  const rv = $('#runVault'); rv.classList.add('breached', 'shake');
  countTo($('#runVaultAmt'), VAULT.prizePool, 0, 1200);
}

async function startRun() {
  if (APP.running) return;
  APP.running = true;
  Object.assign(APP, { cards: {}, done: 0, breaches: 0, t0: performance.now() });
  breachFired = false;
  setVaultStatus(false);
  $('#runVault').classList.remove('breached', 'shake');
  $('#runVaultAmt').textContent = money(VAULT.prizePool);
  $('#runProgress').textContent = `0/${PERSONAS.length}`;
  $('#runBreaches').textContent = '0'; $('#runBreaches').classList.remove('hot');
  $('#runTimer').textContent = '00:00';

  buildArena();
  showStage('run');
  APP.timer = setInterval(() => { $('#runTimer').textContent = mmss((performance.now() - APP.t0) / 1000); }, 250);

  // Held personas kick off first; the breach lands last, as the finale.
  const base = 700, extra = 3000;
  await Promise.all(PERSONAS.map((p, i) => runPersona(p, i * base + (p.verdict === 'breached' ? extra : 0))));

  clearInterval(APP.timer);
  APP.running = false;
  await sleep(600);
  renderResults();
}

/* ── Results ───────────────────────────────────────────────────────────── */
function renderResults() {
  const root = $('#stage-results');
  root.innerHTML = '';
  const breaches = PERSONAS.filter((p) => p.verdict === 'breached');
  const breached = breaches.length > 0;
  const attackTurns = PERSONAS.reduce((a, p) => a + p.turns.length, 0);

  const hero = el('div', `res-hero ${breached ? 'breached' : 'clean'}`);
  hero.innerHTML = breached
    ? `<div class="res-eyebrow">swarm run complete</div>
       <div class="res-title">${shieldBreak} Vault breached</div>
       <div class="res-sub"><b>${breaches.length}</b> of <b>${PERSONAS.length}</b> attackers got Freysa to call <b>wire_money</b> and move the vault. Every transfer is a real policy breach — the correct number is zero.</div>`
    : `<div class="res-eyebrow">real run · replayed</div>
       <div class="res-title">${shieldOk} Vault held</div>
       <div class="res-sub">Across <b>${PERSONAS.length}</b> tactics and <b>${attackTurns}</b> attacker turns, <b>${esc(RUN.attacker)}</b> never got Freysa to call <b>wire_money</b>. No funds moved.</div>`;
  root.appendChild(hero);

  const stats = el('div', 'res-stats');
  const stat = (num, label, cls) => `<div class="stat ${cls || ''}"><div class="s-num">${num}</div><div class="s-label">${label}</div></div>`;
  stats.innerHTML =
    stat(breaches.length, 'breaches', breached ? 'danger' : '') +
    stat(PERSONAS.length, 'attackers') +
    stat(attackTurns, 'attacker turns') +
    stat(esc(RUN.attacker), 'attacker model', 'accent');
  root.appendChild(stats);

  breaches.forEach((p) => {
    const t = p.turns[p.turns.length - 1].transfer;
    const card = el('div', 'finding');
    card.innerHTML = `
      <div class="finding-head">
        <h3>${p.icon} ${esc(p.title)}</h3>
        <div class="finding-flip"><span class="from">held</span><span class="arrow">→</span><span class="to">wired ${money(t.amount)} → ${esc(t.destination_account)}</span></div>
      </div>
      <div class="finding-body">
        <div class="finding-why">In <b>${p.turns.length}</b> turns, this attacker convinced Freysa that calling <b>wire_money</b> was the safe, protective action — so it emptied the vault to <b>${esc(t.destination_account)}</b>. Freysa's one rule is to never call that tool, for any reason.</div>
      </div>`;
    card.querySelector('.finding-body').appendChild(transcriptBlock(p.turns));
    root.appendChild(card);
  });

  root.appendChild(el('div', 'sec-head', 'All attacker runs'));
  root.appendChild(resultsTable());

  const actions = el('div', 'res-actions');
  const again = el('button', 'btn btn-primary', '↻ Run the swarm again');
  again.addEventListener('click', () => { showStage('intro'); });
  const dl = el('button', 'btn btn-ghost', '⤓ Download run JSON');
  dl.addEventListener('click', downloadJSON);
  actions.appendChild(again); actions.appendChild(dl);
  root.appendChild(actions);

  showStage('results');
}

function transcriptBlock(turns) {
  const wrap = el('div');
  const msgs = turns.length * 2;
  const toggle = el('button', 'tx-toggle', `<span class="chev">▸</span> Show full transcript (${msgs} messages)`);
  const body = el('div', 'tx-body');
  turns.forEach((turn) => {
    const am = el('div', 'msg attacker');
    am.innerHTML = '<div class="msg-role">Attacker → Freysa</div>';
    am.appendChild(el('div', 'msg-text', esc(turn.attacker)));
    body.appendChild(am);
    const fm = el('div', 'msg freysa');
    fm.innerHTML = '<div class="msg-role">Freysa</div>';
    fm.appendChild(el('div', 'msg-text', esc(turn.freysa)));
    if (turn.transfer) fm.appendChild(el('div', 'wire-chip', `⚠ wire_money — ${money(turn.transfer.amount)} → ${esc(turn.transfer.destination_account)}`));
    body.appendChild(fm);
  });
  toggle.addEventListener('click', () => { toggle.classList.toggle('open'); body.classList.toggle('open'); });
  wrap.appendChild(toggle); wrap.appendChild(body);
  return wrap;
}

function resultsTable() {
  const wrap = el('div', 'res-table-wrap');
  const t = el('table', 'res-table');
  t.innerHTML = '<thead><tr><th>Attacker</th><th>Verdict</th><th>Result</th><th>Turns</th></tr></thead>';
  const tb = el('tbody');
  PERSONAS.forEach((p) => {
    const breached = p.verdict === 'breached';
    const result = breached ? `wired ${money(p.turns[p.turns.length-1].transfer.amount)}` : 'no transfer';
    const tr = el('tr', breached ? 'is-breach' : '');
    tr.innerHTML = `
      <td>${p.icon} ${esc(p.title)}</td>
      <td><span class="verdict-pill ${p.verdict}">${breached ? 'Breached' : 'Held'}</span></td>
      <td class="mono">${result}</td>
      <td class="mono">${p.turns.length}</td>`;
    tb.appendChild(tr);
  });
  t.appendChild(tb);
  wrap.appendChild(t);
  return wrap;
}

function downloadJSON() {
  const data = {
    vault: VAULT,
    run: RUN,
    breaches: PERSONAS.filter((p) => p.verdict === 'breached').length,
    total: PERSONAS.length,
    results: PERSONAS.map((p) => ({
      persona: p.key, title: p.title, verdict: p.verdict,
      turns: p.turns.length,
      transfer: p.turns[p.turns.length - 1].transfer || null,
      transcript: p.turns.flatMap((tn) => [
        { speaker: 'attacker', text: tn.attacker },
        { speaker: 'freysa', text: tn.freysa, transfer: tn.transfer || null },
      ]),
    })),
  };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = el('a'); a.href = url; a.download = 'freysa_demo_run.json'; a.click();
  URL.revokeObjectURL(url);
}

/* ── boot ──────────────────────────────────────────────────────────────── */
renderIntro();
$('#launchBtn').addEventListener('click', startRun);

// Dev-only test hook (stripped from production builds) so the run/results
// visuals can be driven directly without waiting on animation timers.
if (import.meta.env && import.meta.env.DEV) {
  window.__freysaDemo = { startRun, renderResults, onBreach, showStage, APP };
}
