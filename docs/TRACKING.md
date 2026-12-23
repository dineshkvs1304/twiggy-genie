# Live order tracking

This patch runs on Phase 20. No new packages, secrets or migrations are required.
Open Genie, order a dish, and confirm. Leave chat open to see the server advance
the latest order in that conversation. Open Orders for other orders or after
refreshing the page. The host can also see group orders there.

The simulator advances every ten seconds. The nominal delivery time is forty
seconds. This is independent of the restaurant's estimated delivery time in
minutes. The timer counts down from the most recent server snapshot. Only a
server event can mark a delivery complete. The chat timeline is a live card,
not another chat message or a new model request.

## Transport

The browser sends the session bearer header on a streaming GET to
/api/orders/{order_id}/events. The server validates ownership and the session,
sends a current snapshot and emits another on each status transition. The client
decodes fragmented UTF-8 and SSE frames. Closing the panel stops requests, retry
timers and countdowns. Reopening starts a fresh read.

The Orders panel uses up to two concurrent streams. Other active orders use
GET /api/orders/{order_id}/track every four seconds. A silent stream is aborted
after sixteen seconds. A broken stream backs off, uses a snapshot after three
failures and retries streaming after a successful snapshot. Authentication and
ownership errors stop tracking. Automatic retries are limited to status reads.
The frontend never retries order placement or cancellation.

Cancellation remains available from Orders until dispatch. Only the host owns a
group receipt. Terminal cards give the option to restore an order to the cart.
Reordering does not bypass preview and confirmation.

## Checks

Run node scripts/check_tracking_logic.mjs for framing and decoding tests.
With the seeded local app running on port 8000, run python scripts/check_tracking.py.
The script cuts the first response after its initial chunk, waits for reconnection,
watches delivery and cancels a second order through the API. It creates a fresh
guest and two simulated orders. Run python scripts/check_storefront.py for regression
coverage. Production proxies must pass through streamed responses without buffering.
Recheck streaming on the deployed URL before submission.
