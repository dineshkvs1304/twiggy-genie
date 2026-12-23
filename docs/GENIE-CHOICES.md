# Genie recommendations

Apply this patch over Phase 16 and restart Uvicorn. Refresh the storefront with
Ctrl+F5. No dependency or database changes are required.

Try "show me dosa", then "something cheaper" or "add the second one".
Dishes come from the existing authenticated MCP search. Suggestions are grouped
by case-insensitive dish name, with up to three distinct names. The first result
remains the default for "add it". Lower price compares with the first suggested
dish, keeps the requested quantity and excludes listed allergens from the query.
When no cheaper item matches, Genie keeps the original options.

Only the latest actionable reply has controls. The browser sends an option number.
The server resolves it from the active login's conversation, compares the cart
version, and uses add_to_cart with the expected version. The checkout service
rechecks profile, budget, availability and the preview secret before placement.
The option number is not an order approval. A fresh preview still needs yes.
Above ₹2,000, the second approval is separate.

The browser shows live tool activity, then collapses completed steps. Expand
View activity to inspect the names, durations and outcomes. The chat history
shown on screen lasts until reload. The server keeps one conversation per login,
so use one active chat tab per login. Selecting after an intervening message may
require repeating the search. Groq remains optional for unmatched queries.

Run python scripts/check_genie_ui.py against the local server. The browser check
creates a fresh guest and leaves the selected item in that guest's cart. Run
python scripts/check_genie.py for simulated placement and cancellation. The
competition's hidden tests and official intent evaluation are separate.
