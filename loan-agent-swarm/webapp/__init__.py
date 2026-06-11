"""Web console for the loan-agent adversarial-testing harness.

A small Starlette app that serves a single-page front end for:

* chatting directly with the loan agent under test ("Ada"), and
* launching the funky-sdk attack swarm and watching each sub-agent's attack
  stream in real time, then rendering a results page (cost + findings).

Run it from the ``loan-agent-swarm`` repo with::

    uv run python run_web.py

It talks to the same ADK loan-agent HTTP server the CLI swarm uses, so start
that first (see the top-level README).
"""
