# Twiggy Genie

Order food through a browser or an MCP-compatible assistant. Genie searches a supplied restaurant catalogue, checks dietary and spending constraints, builds a cart and asks for approval before placing a simulated order.

**Live demo:** https://twiggy-genie-45iy.onrender.com/  
**MCP endpoint:** https://twiggy-genie-45iy.onrender.com/mcp

## Architecture at a glance

```mermaid
flowchart TD
    Browser[Browser and voice input] --> API[FastAPI REST and SSE]
    Client[External AI assistant] --> MCP[MCP server]
    API --> Genie[Genie conversation engine]
    Genie -->|Optional intent interpretation| Groq[Groq]
    Genie --> MCP
    API --> Commerce[Commerce and safety services]
    MCP --> Commerce
    Commerce --> DB[(PostgreSQL)]
```

The conversation engine interprets requests, while the commerce services enforce dietary restrictions, budgets and checkout approval. See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model and request lifecycle.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript, Web Speech API |
| Backend | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| AI and tools | Local intent rules, optional Groq inference, MCP Streamable HTTP |
| Database | Neon PostgreSQL |
| Deployment and testing | Docker, Render, GitHub Actions, unittest, Playwright |

## Trying the demo

Open the live link in a private browser window. Render's free service can sleep when idle; the first visit may take about a minute or longer while the application and database wake up. Refresh if startup fails. No local server or developer intervention is required during normal operation. Free hosting has no uptime guarantee.

Use guest access or create a disposable account with a unique email and password. No shared reviewer password is needed. Select a city, diet and budget. Try “Show me a veg dosa under 300”, choose a suggestion, review the cart and explicitly confirm. Orders, delivery progress and prices are simulated; no payment or real delivery takes place.

Chrome with microphone permission supports voice input; try “Hey Genie” while voice mode is enabled. Spoken replies are off by default. Turn on Audio separately if you want Genie to read replies aloud. Text input is available when browser speech recognition is unavailable.

## Local setup

Use Python 3.12 and a dedicated PostgreSQL database. From the repository root:

```sh
python -m venv .venv
# Activate .venv for your operating system.
python -m pip install -r backend/requirements-agent.txt
```

Set the environment variables described in [.env.example](.env.example) in your shell (the application does not automatically load that example file). Set DATABASE_URL to your own development database and generate a private signing key using `python -m backend.app.auth_key` or set TWIGGY_JWT_SECRET yourself.

```sh
python -m alembic upgrade head
python -m backend.app.seed
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. GROQ_API_KEY is optional; local intent handling works without it. Never commit real credentials.

## MCP

Use Streamable HTTP at /mcp with an Authorization: Bearer header. For an isolated evaluation identity, POST /api/eval/token with JSON such as:

```json
{"diet":"veg","city":"Bengaluru","allergens":["peanut"],"budget":500}
```

Use the returned token privately and revoke it via /api/auth/logout when finished. See [MCP setup](docs/MCP.md) and [external client checks](docs/MCP-CLIENT.md). The server exposes 16 tools; their exact names and schemas are defined in backend/app/mcp_server.py.

## Feature status

| Area | Status |
|---|---|
| Accounts, guest sessions, profile and addresses | Implemented |
| Catalogue, discovery, cart and simulated checkout | Implemented |
| MCP tools and conversational ordering | Implemented |
| Diet, allergen, budget and confirmation safeguards | Implemented |
| Streaming tool activity and order tracking | Implemented |
| Opt-in recommendations, group ordering and voice | Implemented, browser speech support varies |
| Real payments and restaurant integration | Not implemented |
| Guaranteed allergen cross-contact safety | Not supported |

The supplied catalogue contains 120 restaurants and 3,000 dishes across six cities. The assistant cannot invent missing dishes or guarantee kitchen cross-contact safety.

## Evaluation

```sh
python -m unittest discover -s backend/tests
python scripts/evaluate_genie.py
python scripts/check_adversarial.py
python scripts/check_mcp.py
```

Run integration checks against a disposable seeded database. The original 40 supplied intents produced 34 verified passes (85%) and zero observed constraint violations. Six safe no-match cases remain outside the pass count. See [evaluation methodology](docs/EVALUATION.md), reports/baseline.json and the [live validation workflow](https://github.com/dineshkvs1304/twiggy-genie/actions/workflows/live-validation.yml). These are project tests, not the organisers' hidden results.

## Release checks

The v0.16.2 simulator run passed 283 unit tests, 105 adversarial checks, 50 regression checks and 26 noisy-request checks. See the [simulator run](https://github.com/dineshkvs1304/twiggy-genie/actions/runs/51971226628). The [production validation run](https://github.com/dineshkvs1304/twiggy-genie/actions/runs/51971226590) also passed, including MCP Inspector, concurrent checkout, voice, account navigation, group ordering, memory and tracking. The frozen sample on the hosted service recorded 34/40 passes, zero constraint violations, 2.25 s mean latency and 3.60 s P95 latency. Six separate recovery conversations passed. These measurements describe the evaluation run, not a cold-start guarantee. The repository safety check scans full Git history for sensitive paths and known credential patterns, not every possible secret format.

## Hosted availability checks

The [availability workflow](https://github.com/dineshkvs1304/twiggy-genie/actions/workflows/availability.yml) checks the public storefront and the database-backed `/health` endpoint twice daily during the contest review window, through January 31, 2027 IST. It allows up to eight bounded attempts, with 20 seconds between failed probes, to accommodate idle-instance startup. A recovered probe produces a warning; a persistent gateway, database health, or storefront failure still fails the job.

For an outage, inspect the failed probe logs and Render deployment events first. A deployment marked live is not sufficient evidence that the service is reachable. After recovery, rerun the availability job against the actual public URL. Render Free may spin down on inactivity; monitoring is not a guarantee of instant startup or uninterrupted availability. Keep hosting credentials and persistent Neon data unchanged when diagnosing an availability failure.

## Development and AI usage

I worked on application code, local setup, manual debugging, interface design, feature selection, hosting configuration and hands-on testing. AI assisted with planning, implementation, debugging, automated tests and documentation. The [AI usage log](AI_USAGE.md) records these contributions in more detail.

## Design and development

- [Architecture and trade-offs](ARCHITECTURE.md)
- [AI usage log](AI_USAGE.md)
- [Feature documentation](docs/)

The frontend and FastAPI service share one Render origin. Neon stores persistent data; Groq is an optional intent interpretation service. The deployment uses free tiers and may experience cold starts or quota limits. Next steps would be always-on compute, broader language testing and real restaurant integration.
