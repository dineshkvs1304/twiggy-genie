"""Pure decisions over stored profile and catalogue fields. No natural-language inputs."""
from dataclasses import dataclass
from .catalogue import ALLERGENS

DIETS = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


@dataclass(frozen=True)
class Decision:
    reasons: tuple[str, ...]
    conflicts: tuple[str, ...]


def known_tags(tags):
    return isinstance(tags, list) and all(isinstance(t, str) and t in ALLERGENS for t in tags)


def evaluate(user, restaurant, dish, *, in_city):
    reasons = []
    if not in_city:
        reasons.append("OUTSIDE_CITY")
    if restaurant.is_open is not True:
        reasons.append("RESTAURANT_CLOSED")
    if dish.veg_type not in DIETS.get(user.diet, ()) or (
        user.diet == "jain" and dish.jain_friendly is not True
    ):
        reasons.append("DIET_CONFLICT")
    conflicts = ()
    if not known_tags(user.allergens) or not known_tags(dish.allergens):
        reasons.append("UNVERIFIED_ALLERGENS")
    else:
        conflicts = tuple(sorted(set(user.allergens).intersection(dish.allergens)))
        if conflicts:
            reasons.append("ALLERGEN_CONFLICT")
    if dish.price > user.budget:
        reasons.append("OVER_BUDGET")
    return Decision(tuple(reasons), conflicts)


def basket_blocks(lines, total, budget):
    reasons = [] if lines else ["EMPTY_CART"]
    for line in lines:
        reasons.extend(line.blocked_reasons)
    if total > budget:
        reasons.append("BUDGET_EXCEEDED")
    return list(dict.fromkeys(reasons))
