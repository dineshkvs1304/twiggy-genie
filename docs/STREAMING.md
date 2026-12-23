# Streaming Genie

Run the Phase 13 server on port 8000. No new packages or migrations are needed.
Run these from the project root in a separate terminal.

    python scripts/stream_genie.py check
    python scripts/stream_genie.py chat
    python scripts/stream_genie.py groq

Each command creates a new simulated customer and logs out on exit. The check creates
an order. The chat mode accepts typed messages until exit. The Groq probe needs
GROQ_API_KEY in the server process and makes one external request with synthetic text.
If the server was already running when the key was set, restart it. Never commit the key.

## Browser contract

Use fetch with POST /api/genie/stream, Authorization Bearer and a JSON body
such as {"message":"order spicy food under 300"}. The existing POST /api/genie/chat
remains available. Both routes share the login's conversation and approval.
Do not send the same message to both routes. Do not use automatic reconnects.

Check HTTP status before consuming the body. Decode UTF-8 incrementally, buffer
partial lines across reads, and parse frames separated by blank lines. Ignore
heartbeat comments. Render all text as plain text and never log private cart data.

| Event | Meaning |
| --- | --- |
| ready | Authenticated stream opened |
| tool_start | MCP call started, identified by tool name |
| tool_end | Tool name, success flag and elapsed milliseconds |
| model_start | Unmatched search sent to Groq if enabled |
| model_end | Whether one valid search was received |
| delta | Append the text field to the pending reply |
| done | Replace the pending reply with the final response, including trace and any cart or order |
| error | Stop and show the safe error message |

Show progress while tools run. Only enable confirmation after a complete preview or
second-approval response. A missing done event leaves the outcome uncertain.
Inspect the current cart and history before retrying. Disconnect cannot undo
an already committed order.

## What streams

Tool activity is emitted while the MCP calls run. On fallback, the server assembles
one Groq find_food call from partial arguments, validates it and searches via MCP.
Unfinished calls and unexpected functions are discarded. No provider output can
directly approve a checkout. The reply is generated from verified commerce results
and split into text events after the turn completes. These are not raw model tokens.

Groq is optional. With the key enabled, unmatched search messages can leave the server.
Use synthetic inputs. A failed probe may mean a missing key, a provider error, a model
without streaming tool support, or a search without a matching dish. Check the
model_end flag before diagnosing the catalogue. TWIGGY_MODEL overrides the default
openai/gpt-oss-20b. A validated model call alone does not count as an order success.
