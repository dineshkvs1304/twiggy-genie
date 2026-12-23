# Genie chat

Use Python 3.11+ and the seeded local database from the previous phases.
Install backend/requirements-agent.txt, start Uvicorn on port 8000 and run
scripts/check_genie.py or scripts/chat_genie.py with Python. These scripts
create test users and simulated order records and revoke the sessions on exit.

POST /api/genie/chat uses the existing bearer token. Send {"message":"order spicy food under 300"}.
Each login has one conversation. The response includes status, reply, and a trace
of MCP tool names, elapsed milliseconds and success flags. A preview also includes
the basket and destination. Render names as text. Never log response bodies.

## Walkthrough

- "Something nice" asks for clarification. A dish name suggests a match.
  "Add it" accepts the suggestion against the saved cart version.
- "Order spicy food under 300" adds a compatible match and previews it.
  "Make it two" changes a single line. "Swap it for something less spicy"
  preserves quantity and looks for a lower spice level.
- Each new message consumes the chat's pending approval. Only a standalone
  affirmative can submit the encrypted preview secret through MCP. "No"
  leaves the cart alone. "Preview" starts a fresh approval.
- Commerce checks expiry, ownership, cart version, price and address.
  Above INR 2000 it rotates the secret and requires a second affirmative.
  A hard budget still wins. "Track my order" and "cancel my order" refer
  to the latest order placed in this session.
- A short PostgreSQL lease serializes chat turns without keeping a connection
  open while awaiting MCP. After an interruption inspect orders before retrying.
  A second tab sharing the same session also shares the pending preview.

## Optional language model

By default the parser runs locally. Setting GROQ_API_KEY in the server environment
enables a fallback for unmatched searches. This sends the user message to Groq.
Use synthetic inputs only for demonstrations. TWIGGY_MODEL defaults to
openai/gpt-oss-20b. The provider can propose one find_food search. No catalogue
descriptions, MCP credentials or approvals are provided to the model. The server
validates the result and only offers a suggestion. Provider errors give no match.
TWIGGY_MCP_URL is a trusted server setting. Keep the loopback default locally.
Never point it at an untrusted host because it receives the user's bearer token.

The parser covers a limited vocabulary, not arbitrary language. Light meals
have no nutrition filter. Search inspects up to 20 restaurants and uses catalogue
allergen labels only. Multi-line edits may need manual cart controls.
The live checks are regression tests, separate from the competition eval suite.
