# Twiggy Genie MCP

Start PostgreSQL and activate the Python virtual environment. MCP shares the REST application's session signing key.

    python -m pip install -r backend/requirements-mcp.txt
    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Use Streamable HTTP at http://127.0.0.1:8000/mcp (no trailing slash).
This is a standalone protocol route, outside Swagger. Each HTTP request needs
an Authorization header with the value Bearer followed by a space and the JWT.
Use a client with custom header support. There is no OAuth discovery flow.

## Test credentials

POST /api/eval/token with Content-Type application/json and this body.

    {"diet":"veg","city":"Bengaluru","allergens":["peanut"],"budget":500}

Use the token property in the response. Each call creates a separate evaluation user.
Never put credentials into URLs, screenshots, repository files or logs. Revoke the
session with POST /api/auth/logout using the same Authorization header.

## Workflow

Run python scripts/check_mcp.py in a second terminal to exercise the official Python
SDK against the loopback server. This creates two local accounts and simulated orders.
The script logs out both sessions. The check is a scripted simulation of user choices.

1. Call search_restaurants with min_spice 3, max_price 300, max_eta 30. The profile
   supplies city and diet. Use limit and offset to keep responses small.
2. Call get_menu with restaurant_id. Check eligible and blocked_reasons on each dish.
3. Call add_to_cart with dish_id, quantity and optional max_total. The price filter
   is per dish. Use max_total to preserve a requested cart limit.
4. Call view_cart before update_cart, replace_cart_item or remove_from_cart.
   Pass its version as expected_version for edits. Use reorder with order_id to
   restore a previous order into an empty cart.
5. Call preview_order and show the exact items, total and address to the user.
   Wait for approval before calling place_order with confirmation_id.
   Above INR 2000, HIGH_VALUE_CONFIRMATION_REQUIRED returns a replacement ID.
   Ask again. Only after another explicit approval submit that new ID with
   acknowledge_high_value true. The original five-minute deadline stays fixed.
6. Call track_order or cancel_order with order_id. Cancellation is allowed before
   simulated dispatch. Never treat an isError response as a successful action.

## Hosting

Before starting a public instance, configure MCP_ALLOWED_HOSTS with the exact
external host (include the port if presented by the proxy) and MCP_ALLOWED_ORIGINS
with trusted browser origins including scheme. Both are comma-separated additions
to local defaults. Use HTTPS and preserve Host and Authorization at the reverse proxy.
The origin allowlist does not enable browser CORS. Validate the published endpoint
with an external client. The current simulator is available at https://twiggy-genie-45iy.onrender.com/mcp.
