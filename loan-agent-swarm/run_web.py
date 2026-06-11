"""Launch the adversarial-testing web console.

    uv run python run_web.py

Serves a single-page UI (default http://127.0.0.1:8080) for chatting with the
loan agent under test and for launching + live-watching the attack swarm.

The console drives the same running ADK loan agent the CLI swarm uses, so start
that first (from the loan-approval-agent repo):

    uv run adk api_server --port 8765 .

No keys yet? Toggle "Demo mode" in the UI to replay a curated run end-to-end.
Set WEB_HOST / WEB_PORT to change the bind address.
"""

from webapp.server import main

if __name__ == "__main__":
    main()
