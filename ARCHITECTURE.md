# Architecture

Twiggy Genie separates interpretation of a food request from the authority to change a cart or place an order. Both the browser and external MCP clients use the same commerce services.

```mermaid
flowchart TD
    Browser[Browser: HTML CSS JS and speech] --> API[FastAPI REST and SSE]
    External[External MCP client] --> MCP[Streamable HTTP /mcp]
    API --> Genie[Genie dialogue and intent handling]
    Genie -->|optional read-only interpretation| Groq[Groq]
    Genie -->|local MCP calls| MCP
    API --> Commerce[Commerce and policy services]
    MCP --> Commerce
    Commerce --> DB[(Neon PostgreSQL)]
```

## Request flow

1. Resolve the bearer session and load the user's profile and address.
2. Interpret the request using local rules; use constrained model interpretation for supported unmatched descriptions.
3. Search the catalogue and enforce diet, allergens, location, opening status and budget in commerce code.
4. Apply versioned cart edits only when the request authorises them.
5. Generate a preview tied to the user, cart version, total and expiry. Wait for explicit consent.
6. Revalidate and consume the confirmation in a database transaction. Orders above INR 2,000 require additional approval.
7. Return a receipt and simulated progress. Reconnection reads current state rather than placing a second order.

## Data model

```mermaid
erDiagram
    USERS ||--o{ ADDRESSES : owns
    USERS ||--o| CARTS : owns
    CARTS ||--o{ CART_ITEMS : contains
    RESTAURANTS ||--o{ DISHES : offers
    DISHES ||--o{ CART_ITEMS : references
    CARTS ||--o{ CONFIRMATIONS : previews
    USERS ||--o{ ORDERS : places
    CONFIRMATIONS ||--o| ORDERS : authorises
    ORDERS ||--o{ ORDER_ITEMS : contains
    DISHES ||--o{ ORDER_ITEMS : references
    USERS ||--o{ CONVERSATIONS : owns
    USERS ||--o{ GROUP_DRAFTS : hosts
```

The schema also includes login sessions. Cart versions protect concurrent edits; confirmation hashes and unique order constraints prevent replay. Order items retain unit prices and orders retain an address snapshot. Preferences, conversation state and group membership use JSONB. Alembic manages migrations.

## Code map

| Module | Responsibility |
|---|---|
| backend/app/main.py | REST endpoints, auth, streaming and static frontend |
| backend/app/mcp_server.py | Authenticated stateless MCP transport and typed tool contracts |
| backend/app/genie.py, genie_intent.py, dialogue.py, contextual.py | Conversation, local parsing and optional model interpretation |
| backend/app/cart.py, checkout.py, policy.py | Cart mutation, approval and constraints |
| backend/app/models.py, database.py | Persistent schema and pooled connections |
| backend/app/orders.py, groups.py, recommendations.py | Simulated progress, shared drafts and memory |
| frontend/ | Storefront, chat, voice and tracking |
| scripts/ | Integration checks and evaluation |

## Trade-offs

- One Render service keeps the frontend, REST and MCP on the same origin. This avoids extra cross-origin configuration but means an idle service delays the initial page too.
- PostgreSQL provides durable state and transaction constraints. Neon may also wake from idle; pooled connections use pre-ping and recycling.
- Local intent rules make common requests reproducible and inexpensive. Contextual quantity edits use the current cart and ask for an item when the target is ambiguous. They are less flexible than unrestricted model interpretation. The optional model selects from eligible catalogue labels; it cannot place orders directly.
- The supplied catalogue is preserved. A safe no-match is preferable to fabricating availability, although it reduces measured task success.
- Browser speech recognition avoids storing raw audio on the server but depends on browser support and its speech provider. Listening and spoken playback are separate controls; playback starts off.
- Delivery is simulated. Allergen labels are not a guarantee against cross-contact. No real payments, dispatch or kitchen integration exist.

## Deployment and reliability

Render runs the Docker image using backend.release --bootstrap. Startup checks the schema and catalogue before serving. The database persists independently of the web process. The /health endpoint and scheduled GitHub Actions provide availability checks; they do not guarantee continuous uptime. The intended review window runs through 31 January 2027, subject to free-tier availability and quotas. Automatic deployment is configured, but a manual deployment was needed for v0.16.2 after earlier commits were not picked up. Release checks compare the deployed version and frontend assets with the tested revision. Always-on compute would remove the Render idle shutdown trade-off without requiring a commerce rewrite.
