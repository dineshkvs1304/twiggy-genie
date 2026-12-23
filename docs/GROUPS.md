# Group orders

Apply this patch over Phase 19. With the development environment active, run
python -m alembic upgrade head before starting the app. Revision 0004 adds
group_drafts. It does not replace any existing tables.

## Demo

Open Group order and start a group. Share the invitation only with participants.
Use a separate browser profile or private window on the same laptop for a second
customer. A localhost link cannot reach another laptop. Use the deployed HTTPS
origin for remote friends. Both profiles must be in the same city. Configure diets
and allergies before adding dishes. Opening an invitation does not join automatically.

Each participant opens Choose my dishes, searches and adjusts their own portions,
then returns to the group board. The board polls every three seconds while open.
The separate personal cart and the Genie chat remain personal. The host reviews
the combined bill and destination and explicitly confirms. Above ₹2,000 a second
approval is required. The host alone receives the order and tracks it in Orders.
Subtotals are informational. There is no payment collection or financial split.

## Boundaries

The design supports a host plus 11 guests with aliases. Drafts and invitations
expire after two hours. The URL fragment carries an opaque invitation. The server
stores its digest, accepts the token in the join body and requires authentication.
Anyone with the link and a matching city can join until the group closes or fills.
No names, addresses, tokens or profile restrictions are shown to other members.
Members can see each other's food choices. The active group link is held in the
browser session. Keep the link to rejoin an open group after switching groups.
Expired records are inaccessible via the API but not automatically purged.

All edits lock one draft row. A mismatched version returns STALE_GROUP. Reopen
the board before retrying. Quantities belong to authenticated users. The host
profile must allow the entire basket, and each member must be eligible for their
own portion and subtotal. If an item conflicts with another guest's allergy,
it is not automatically excluded from someone else's portion. Never assume
cross-contact safety. Diet and allergen decisions use the dataset's labels.

Group checkout revalidates prices, availability, delivery city, participant
profiles and budgets. The group ID forms part of the signed-off destination and
the version is bound into the quote. A change requires a fresh preview. Previewing
a new personal or group order supersedes the host's previous confirmation.
Checkout commits the order and closes the draft in one transaction.

## Tests

Run python -m unittest discover -s backend/tests with the seeded PostgreSQL
database. With the app on 127.0.0.1 port 8000, run python scripts/check_groups.py.
It races two edits then runs separate browser contexts and one simulated checkout.
Use python scripts/check_storefront.py to check the original personal flow.
