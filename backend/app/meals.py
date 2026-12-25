"""Plan a small basket without mutating it. All candidates come from authenticated MCP."""
import re

from .genie_intent import Search, local_search


def plan(text):
    if re.fullmatch(r"(?:build|suggest|plan) (?:me )?a meal(?: under ?₹?\d+)?", text):
        amount = re.search(r"\d+$", text)
        return [], int(amount[0]) if amount else None
    if not re.match(r"^(order|add|get me|i want) ", text) or " and " not in text:
        return None
    parts = text.split(" and ")
    if len(parts) > 5:
        raise ValueError
    requests = [local_search(part) for part in parts]
    if any(not r or not r.query for r in requests):
        raise ValueError
    cap = min((r.budget for r in requests if r.budget), default=None)
    minutes = min((r.minutes for r in requests if r.minutes), default=None)
    avoid = sorted({a for r in requests for a in r.avoid})
    for request in requests:
        request.avoid = avoid
        request.minutes = minutes
        request.veg = any(r.veg for r in requests)
        request.jain = any(r.jain for r in requests)
        request.eggetarian = any(r.eggetarian for r in requests)
        if request.nonveg and (request.veg or request.jain or request.eggetarian):
            raise ValueError
    return requests, cap


async def propose(spec, cart, search):
    requests, cap = spec
    available = min(cart["budget"], cap or cart["budget"]) - cart["total"]
    if available <= 0:
        return None
    chosen = []
    if requests:
        for request in requests:
            options = await search(request, available)
            if not options:
                return None
            dish = min(options, key=lambda d: (d["price"], d["eta_minutes"]))
            chosen.append((dish, request))
    else:
        request = Search(query="")
        options = await search(request, available)
        mains = [d for d in options if d["cuisine"] != "Desserts"]
        sides = [d for d in options if d["cuisine"] == "Desserts"] or mains
        # Prefer a quick, highly rated combination inside the remaining budget.
        pairs = ((a, b) for a in mains for b in sides if a["name"] != b["name"]
                 and a["price"] + b["price"] <= available)
        pair = min(pairs, key=lambda p: (max(d["eta_minutes"] for d in p),
                   -sum(d["rating"] for d in p), sum(d["price"] for d in p)), default=None)
        if not pair:
            return None
        chosen = [(dish, request) for dish in pair]
    quantities = {d["dish_id"]: r.quantity for d, r in chosen}
    total = sum(d["price"] * r.quantity for d, r in chosen)
    if total > available or len(quantities) != len(chosen):
        return None
    preferences = {d["dish_id"]: r.model_dump(include={"avoid", "minutes", "veg", "jain", "nonveg", "eggetarian"})
                   for d, r in chosen}
    lines = [f'{r.quantity} × {d["name"]} from {d["restaurant"]} · ₹{r.quantity * d["price"]}'
             for d, r in chosen]
    reply = "\n".join(lines) + f"\n₹{total} for these items · ₹{available-total} left. Add all to cart?"
    return dict(quantities=quantities, expected_version=cart["version"], max_total=cap), preferences, reply
