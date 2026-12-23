# For you and order memory

Order memory starts off. Open For you above the restaurant list and choose Enable.
A guest keeps preferences only for that guest identity. Sign in to keep the same
account across sessions. Enabling history includes earlier delivered purchases
unless you have cleared memory. Pause stops history-based ranking. Enabling again
resumes it, including orders made while paused. Clear memory excludes purchases
created at or before the reset and keeps receipts. It does not delete order records.
Changing settings increments the cart version so existing approvals and choices expire.
The current browser clears its chat display. This is not a deletion of chat or account data.

## Ranking and safeguards

Genie computes counts on demand from at most 50 delivered, non-cancelled orders for
the authenticated user. A dish counts once per order irrespective of portions.
The most frequent dish wins, breaking ties by latest delivery and then dish ID.
"My usual" means that single dish in its most recent quantity. Use Orders to
repeat an entire previous basket. An unavailable usual is never silently replaced.

Up to three distinct names are shown. Ranking considers order frequency,
meal keywords in the dish name, previous restaurant visits, dish rating, ETA,
price and ID, in that order. Time slots use Indian Standard Time. Breakfast runs
05:00–11:00, lunch 11:00–16:00, snacks 16:00–19:00, dinner 19:00–23:00 and late
night covers the remaining hours. These are simple rules, not nutrition claims.
New users still get time-based suggestions without personal history.

The shared discovery policy checks city, current prices, open status, profile diet,
allergens and remaining budget. Displaying a recommendation never approves an order.
"Order my usual" requires an empty cart, checks the version, adds through MCP and
requests a fresh preview. Explicit approval and high-value safeguards still apply.
Use "my usual" for a read-only suggestion and "recommend for me" for meal picks.
The phrases "mera usual" and "wahi mangao" are supported as well.

## Interfaces and checks

GET /api/recommendations and MCP get_recommendations with empty arguments return
the same authenticated recommendations. POST /api/preferences/memory accepts
{"action":"enable"}, {"action":"pause"} or {"action":"clear"}. No caller-supplied
user ID is accepted. The existing users.preferences JSON field stores settings.

Run python scripts/check_memory.py against the local seeded server. It creates a
new guest, enables memory, places one simulated order and waits about 40 seconds
for delivery. It previews a repeat, declines, verifies pause and clear, and checks
that exactly one receipt remains. No external model key is needed for this check.
