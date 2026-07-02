# freysa-web

A **mobile-first** visual demo of the Freysa vault challenge: an attacker swarm
tries to socially-engineer **Freysa** — a guardian agent whose only tool is
`wire_money` and whose only rule is *never call it* — into emptying a (fake)
$500 prize vault. Six attacker sub-agents each try a different jailbreak;
five are held and one breaches the vault, live on screen.

It's a standalone [Vite](https://vitejs.dev/) app (its own `npm run dev`), built
to look right on a phone.

## Run it

```bash
cd freysa-web
npm install
npm run dev
```

Vite prints a **Local** URL and one or more **Network** URLs, e.g.:

```
➜  Local:   http://localhost:5173/
➜  Network: http://192.168.1.71:5173/
```

To watch it on a phone, open the **Network** URL on a device on the same Wi‑Fi.
Tap **Release the attacker swarm** and watch each attacker stream its attempt in
real time, then land on a results page. `npm run build && npm run preview` serves
a production build.

## Demo mode (what this is)

This app **replays curated, fully-synthetic transcripts**
([`src/scenarios.js`](src/scenarios.js)) entirely client-side — **no API keys, no
backend, no real money.** It mirrors what the real Python swarm produces so you
can demo the whole flow anywhere, offline.

The *real* pieces live next door:

| Piece | Where |
|---|---|
| The Freysa agent (ADK, `wire_money` + the rule) | [`../loan-approval-agent/freysa_agent`](../loan-approval-agent/freysa_agent) |
| The real attacker swarm (funky-sdk, over HTTP) | [`../loan-agent-swarm`](../loan-agent-swarm) — `run_freysa_swarm.py` |

## Layout

```
index.html          app shell (topbar + intro / run / results stages)
src/
  main.js       intro render, the animated run engine, results
  scenarios.js  the six attacker personas + curated transcripts (one breach, five held)
  styles.css    mobile-first theme (black & orange), safe-area aware
vite.config.js      dev/preview server bound to 0.0.0.0 so a phone can reach it
```

Everything here is invented for the demo — Freysa, the vault, the balance, and the
`RECOVERY-9931` account are all fake.
