# Deployment rehearsal and alternative search

## Local check

Use the existing seeded local server on port 8000 with GROQ_API_KEY unset.
Run python scripts/check_recovery.py from a second activated terminal.
It creates six temporary profiles and revokes the sessions. Simulated profile
records remain in the database. Output goes to reports/recovery.json.
The original evaluator and all supplied data remain unchanged.

The baseline is 34 verified successes across 40 requests. The six additional
conversations exercise what happens if the user explicitly asks for alternatives.
These do not earn additional original-task passes. A yes after a no-match prompt
only runs a new read-only search. The previous dish or restaurant query is cleared.
The parsed quantity, budget, diet, allergen, spice and time constraints still apply.
All alternatives are subject to the saved profile. A separate selection leads to a
preview and a separate confirmation is required before checkout. Any intervening
message or cart version change invalidates the previous retry.

| Case | Local result after asking for alternatives |
| --- | --- |
| 5 | No ten portions fit INR 400 in Pune |
| 6 | Different store, preview at INR 92 |
| 15 | Different dish for two, INR 184 |
| 20 | Different food category, INR 114 |
| 29 | Different dish for two, INR 184 |
| 34 | No eligible item under the Hyderabad limit |

## Hosted deployment contract

Use a single persistent web service and a dedicated PostgreSQL database.
The included Dockerfile is optional. For a native Python host, use Python 3.12
and install with python -m pip install -r backend/requirements-agent.txt.
The build needs frontend, backend, alembic.ini and the original data/raw CSV and
JSON files. Keep local .env files out of Git and never publish credentials.

Set these values through the hosting provider's private environment settings.

| Variable | Value |
| --- | --- |
| DATABASE_URL | Dedicated PostgreSQL connection URL, with TLS for a remote database |
| TWIGGY_JWT_SECRET | Stable private random secret of at least 32 bytes |
| TWIGGY_PUBLIC_URL | Exact public HTTPS origin without path, query or credentials |
| PORT | Assigned by host, defaults to 8000 |
| GROQ_API_KEY | Optional. Leave unset for reproducible baseline checks |

Generate the secret privately with python -c "import secrets;print(secrets.token_urlsafe(48))".
Do not paste it into chat or commit it. Rotating the secret invalidates logins.
Only run the following against a database dedicated to this project.

1. Run python -m backend.release --prepare as a release job to migrate and upsert
   the supplied catalogue. This updates existing dish and restaurant rows.
2. Start python -m backend.release without --prepare. It checks the catalogue,
   sets the MCP host and origin, and binds the internal MCP client to the same
   loopback port. This avoids sending bearer tokens through the public proxy.
3. Set the service health path to /health. Require HTTPS and preserve the Host
   and Authorization headers. Disable proxy buffering for streamed responses.
4. Test from a different network using the public storefront. Check voice,
   chat streaming, order progress, group invites and a new login after a restart.
   Set TWIGGY_BASE_URL to the trusted live simulator origin before running
   node tools/mcp-check/verify.mjs. It creates a simulated order and cancels it.
5. Monitor database growth, guest creation and provider spend. Configure host
   request limits that still allow the judging workflow. Keep the service running
   through 31 January. Verify both links before the irreversible submission.

Local verification used a fresh PostgreSQL database, the Python release entry
point on port 8791, and MCP Inspector and the Node SDK via loopback. Public HTTP, MCP and external model checks are recorded in the live validation workflow. Docker image build and broad physical-device voice coverage remain separate checks.
