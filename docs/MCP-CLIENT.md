# Verify Twiggy with external clients

Start the Phase 11 FastAPI app on 127.0.0.1:8000 using the local development database.
Use Node 24.24.0 (tested) and run these commands from tools/mcp-check.

    npm ci --ignore-scripts --no-audit --no-fund
    npm run check
    npm run demo

The automated check uses Inspector CLI for discovery and view_cart, then the JavaScript SDK
for a scripted simulated order. It temporarily writes an Inspector config under the OS temp
directory, removes it after the CLI exits and revokes the evaluation session when done.
Keep this terminal private. Each invocation creates a disposable user. Simulated order
history persists. Never set TWIGGY_BASE_URL to a real commerce service.

The demo uses a separate evaluation account and waits for yes before placing the order.
Type no to decline. If you approve, respond to the cancellation prompt before dispatch
(30 seconds from placement). The order simulator reaches delivery after 40 seconds.

For a hosted test, set TWIGGY_BASE_URL to the trusted HTTPS origin of your own
Twiggy simulator without /mcp, configure the host allowlist per docs/MCP.md and repeat
the check. Local results do not establish public reachability.

For manual Inspector use, run npm run inspect -- --web. Keep the local Inspector session
private. Choose Streamable HTTP with URL http://127.0.0.1:8000/mcp. Supply an
Authorization header with Bearer followed by a space and a fresh evaluation token from
the procedure in docs/MCP.md. Connect and list tools. Call view_cart with an empty object.
Avoid saving tokens or sharing screenshots of headers. Log out and close Inspector afterwards.
