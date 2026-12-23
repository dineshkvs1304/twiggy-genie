# Storefront and Genie upgrade

Apply to Phase 22. No new database migration, provider key or runtime dependency.
The homepage has a scrollable cuisine selector. Select a cuisine again to clear it.
The storefront uses existing food imagery and fonts. See VOICE.md for voice controls.

## Decisions worth testing

* “Can you get me two masala dosas for less than 500 rupees?” On the supplied
  Bengaluru catalogue, two start at ₹544. The extra single-portion lookup
  explains the shortfall without raising the cap or adding an item.
* “Show me dosa”, “compare them”, “add the cheapest”. The comparison uses
  the visible options and the requested quantity. A stale version invalidates
  selection. A lower-spice swap prioritises shared dish words, then price and ETA.
* With a ₹1,000 budget, order fruit custard, add masala dosa, say “make it two”,
  then “fruit custard”. The pending edit is scoped to the next message and
  cart version. A correction like “yes but change it to one” triggers a new
  preview instead of placement.
* “Build a meal under 400” proposes two distinct items. It prefers a quick
  non-dessert and dessert pair, using non-dessert alternatives when the
  dessert list is empty. This is a price and time heuristic, not nutrition advice.
* “Order 2 fruit custards and 1 masala dosa under 600” proposes separate quantities.
  Say “add all”, then review the actual cart. The proposal can include multiple
  restaurants. The simulator supports that. Up to five distinct items can be
  requested with “and”. Complex modifiers may require separate requests.

## Trust boundaries

Genie parses common requests locally. An optional model can still propose a
validated search for unmatched queries. It cannot place orders. The new logic
does not require a model. Tool 14, add_bundle, accepts a map of dish IDs to
positive quantities, an expected cart version and optional max_total. The
server locks the cart, builds the complete proposed basket and checks all
existing safety rules before committing once. Any rejection leaves every
line unchanged. Client prices and policy overrides are rejected. Adding a
bundle never approves an order. The separate preview and checkout tools
retain ownership, expiry and high-value checks.

## Reproduction

Run Uvicorn locally on port 8000 with the supplied dataset, a development
database and GROQ_API_KEY unset. Use an activated second terminal.

```powershell
python -m unittest discover -s backend/tests
python scripts/check_conversation.py
python scripts/check_mcp.py
python scripts/check_adversarial.py
python scripts/check_voice.py
python scripts/check_genie_ui.py
python scripts/check_storefront.py
python scripts/check_tracking.py
python scripts/evaluate_genie.py
node tools/mcp-check/verify.mjs
```

Use the existing Playwright browser installation and MCP Inspector dependencies.
These tests create simulated user records and orders. Reports in reports/upgrade
capture this run. The previous Phase 22 results remain in reports/baseline.json.
The local run recorded 34 verified successes from 40, six safe no-match outcomes,
zero observed violation cases, 3.15 mean tools per task and no model calls.
The 60 independent adversarial checks include 22 new bundle rejection cases.
They do not reveal private competition tests. A live provider run, real voice
quality and public deployment still require separate validation.
