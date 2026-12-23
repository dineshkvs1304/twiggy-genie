# Discovery and cart controls

Apply this update over Phase 15. Keep the existing database, server configuration and images.
Start the local app and visit http://127.0.0.1:8000/. Reload with Ctrl+F5 after updating.

- Restaurants and Dishes share the server's discovery response. The client displays
  dishes in groups of 12. The service returns up to 20 restaurants, enough for each
  city in the provided dataset. A larger catalogue would need server pagination.
- The menu searches within active discovery matches. Mild means spice levels 0 to 2.
  Fits budget compares one extra serving with the remaining basket budget.
- The cart offers same-restaurant swaps. Lower price compares entire lines. Less
  spicy requires a strictly lower spice level and may increase the total. Read the
  new total and allergen labels before applying a swap.
- Swaps use the saved profile and active cart budget. Temporary search filters and
  preferences mentioned only in chat are not permanent profile restrictions.
  Save dietary restrictions and allergies in the profile before ordering.
- The browser submits one versioned replacement. The API rechecks safety and prices
  under the cart lock. When a swap is stale, the browser reloads the current cart
  without replaying the change. Checkout still requires a fresh preview.

## Verify locally

Use the project root and the same Node and Python environment as Phase 15.

    node scripts/check_discovery_logic.mjs
    python scripts/check_discovery.py
    python scripts/check_storefront.py

The browser checks need the development backend on port 8000 and Playwright Chromium.
They create disposable guest profiles. The discovery test clears its own test cart
to simulate a second client. The storefront regression also places simulated orders.
