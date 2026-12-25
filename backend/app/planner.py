"""Group suggestions use a common diet and all exclusions for every portion."""
import re

from .genie_intent import Search, WORDS, local_search

PEOPLE = {**WORDS, "five": 5, "six": 6, "seven": 7, "eight": 8}
SIZE = r"(?:[1-9]\d?|one|two|three|four|five|six|seven|eight)"
GROUP = re.compile(
    rf"(?:plan|build|suggest|find|get me|order) (?:a )?(?:(cheapest|best|fastest) )?"
    rf"(?:(veg|vegetarian|jain) )?(?:meal|meals|lunch|dinner|breakfast) for ({SIZE})"
    r"(?: people| friends| guests)?(?: (.*))?"
)
MAIN = re.compile(r"thali|dosa|biryani|paratha|rice|bhature|bowl|khichdi|noodles|kathi roll|idli|upma|pav bhaji|vada pav", re.I)


def parse_group(text):
    text = re.sub(r"^(?:we're|we are|there are) (" + SIZE + r")(?: people| of us)? (?:get us |plan |suggest )?(?:a )?(meal|dinner|lunch|breakfast)\b",
                  r"plan \2 for \1", text)
    text = re.sub(r"^(?:get us|we need) ", "plan ", text)
    match = GROUP.fullmatch(text)
    if not match:
        return None
    mode, diet, number, limits = match.groups()
    size = PEOPLE.get(number) or int(number)
    if not 2 <= size <= 12:
        raise ValueError("How many people should I plan for, from 2 to 12?")
    filters = " ".join(filter(None, [diet, limits]))
    request = local_search(filters) if filters else Search(query="")
    if not request or request.query or request.quantity != 1:
        raise ValueError("Which shared diet, allergens and total budget should I use for everyone?")
    return mode or "best", size, request


def optimise(options, mode, size, available):
    """Compare all feasible splits across one or two mains."""
    dishes = [d for d in options if MAIN.search(d["name"]) and d["price"] <= available]
    if not dishes:
        return [], None
    floor = min(d["price"] for d in dishes) * size
    if floor > available:
        return [], floor
    # Collapse equivalent variants before comparing splits.
    def quality(d):
        if mode == "fastest":
            return d["eta_minutes"], -d["rating"]
        return -d["rating"], d["eta_minutes"]
    unique = {}
    for d in sorted(dishes, key=quality):
        unique.setdefault((d["name"].split(" (")[0], d["price"]), d)
    ranked = sorted(unique.values(), key=lambda d: d["price"])
    best, plan = None, []
    def consider(a, b, n):
        nonlocal best, plan
        total = a["price"] * n + b["price"] * (size - n)
        if total > available:
            return
        rating = round(a["rating"] * n + b["rating"] * (size - n), 2)
        eta = max(a["eta_minutes"], b["eta_minutes"])
        score = {"cheapest": (total, -rating, eta), "fastest": (eta, total, -rating),
                 "best": (-rating, total, eta)}[mode]
        if best is None or score < best:
            best = score
            plan = [(a, n)] + ([(b, size - n)] if n < size else [])
    for i, a in enumerate(ranked):
        if a["price"] * size > available:
            break
        consider(a, a, size)
        for b in ranked[i + 1:]:
            if a["price"] * (size - 1) + b["price"] > available:
                break
            if a["name"].split(" (")[0] == b["name"].split(" (")[0]:
                continue
            for n in range(1, size):
                consider(a, b, n)
    return plan, floor


def describe(plan, size, mode, available, request, version):
    total = sum(d["price"] * n for d, n in plan)
    lines = [f'{n} × {d["name"]} from {d["restaurant"]} · ₹{n*d["price"]} · ★ {d["rating"]} · '
             f'{d["eta_minutes"]} min · Listed allergens: {", ".join(d["allergens"]) or "none listed"}'
             for d, n in plan]
    goal = {"best": "Highest average rating", "cheapest": "Lowest total", "fastest": "Earliest arrival"}[mode]
    reply = f"{goal} for {size} people, one portion each.\n" + "\n".join(lines)
    reply += f"\n₹{total} total · ₹{total/size:.2f} each on average · ₹{available-total} left. Add all to cart?"
    args = dict(quantities={d["dish_id"]: n for d, n in plan}, expected_version=version, max_total=request.budget)
    prefs = request.model_dump(include={"avoid", "minutes", "veg", "jain", "nonveg", "eggetarian"})
    return dict(args=args, preferences={key: prefs for key in args["quantities"]},
                group=dict(size=size, request=request.model_dump())), reply
