# Twiggy web storefront

Start the Phase 14 backend from the project root and visit http://127.0.0.1:8000/.
FastAPI serves the frontend directory after its API and MCP routes. No Node build
or extra server is required. Keep the frontend folder in the deployment image.

A new tab starts a simulated guest profile through the evaluation token API.
The initial profile uses Bengaluru city centre, an unrestricted nonveg diet,
no declared allergens and a ₹500 budget. Use the delivery button to adjust
preferences before adding food. The cart must be empty to change profiles.
Sign in to return to a persistent account. Guest orders and carts do not transfer.
Session tokens live in sessionStorage. Saved restaurant IDs are local to the browser.
For a public deployment, account for guest record growth and rate-limit creation.

Search and menu results reflect the active filters and profile. Restaurant
prices and ETAs are the minimums among matching dishes, possibly different
dishes. Cart totals come from the server. Cuisine photographs are generated
illustrations. Some cuisines have fewer illustrations than restaurants.
Delivery is simulated. A typed address does not geocode to precise coordinates.

The chat shows tool events, a short cart summary and explicit confirmation controls.
Open Orders for status updates every five seconds. After a connection failure,
check orders before repeating a purchase. Chat history in the page lasts until reload.

## Checks

Run python -m unittest discover -s backend/tests with the seeded development database.
For optional browser coverage install Playwright and its Chromium browser, then run
python scripts/check_storefront.py while the local backend is running. Set
CHROMIUM_PATH to an installed Chromium executable to use that instead. The script
creates a guest and simulated orders. It checks responsive layout, saved filters,
menu, cart, cancellation, streamed chat and both high-value approvals.

DM Sans and Lucide license files are included beside the local assets.
