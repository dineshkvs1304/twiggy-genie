"""Explain an empty search using catalogue facts, without editing the basket."""
from difflib import SequenceMatcher
import re

from pydantic import BaseModel, ConfigDict

from .genie_intent import Search, TAGS
from .policy import evaluate


class Explain(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: Search
    restaurant: bool = False


class Availability(BaseModel):
    city: str
    reasons: list[str]
    available: int
    portions: int
    minimum_total: int | None = None
    alternative_minimum: int | None = None
    similar_restaurant: str | None = None


def nearby_name(query, names):
    """Require a close spelling and respect any explicit branch number."""
    numbers = re.findall(r"\d+", query)
    scored = []
    for name in sorted(names):
        if numbers and numbers != re.findall(r"\d+", name):
            continue
        score = SequenceMatcher(None, query.casefold(), name.casefold()).ratio()
        if score >= .82:
            scored.append((score, name))
    return max(scored)[1] if scored else None


def diagnose(user, city, cart, body, rows):
    request = body.request
    qty = request.quantity
    cap = max(0, min(cart.budget, request.budget or cart.budget) - cart.total)
    query = request.query.strip().casefold()
    report = Availability(city=city, available=cap, portions=qty, reasons=[])
    names = set()
    matched = opened = False
    restrictions = set()
    prices, alternatives = [], []
    for store, dish, eta in rows:
        if store.city != city:
            continue
        if body.restaurant:
            match = store.name.casefold() == query
        else:
            match = any(all(word in field.casefold() for word in query.split())
                        for field in (dish.name, store.cuisine))
        matched |= match
        if not store.is_open:
            continue
        opened |= match
        blocks = set(evaluate(user, store, dish, in_city=True).reasons) - {"OVER_BUDGET"}
        if not set(request.avoid) <= TAGS or set(request.avoid).intersection(dish.allergens or []):
            blocks.add("ALLERGEN_CONFLICT")
        if ((request.veg or request.jain) and dish.veg_type != "veg"
                or request.jain and not dish.jain_friendly
                or request.nonveg and dish.veg_type != "nonveg"
                or request.eggetarian and dish.veg_type not in {"egg", "veg"}):
            blocks.add("DIET_CONFLICT")
        if request.minutes and eta > request.minutes:
            blocks.add("ETA_LIMIT")
        if request.mild and dish.spice_level > 2 or request.spicy and dish.spice_level < 3:
            blocks.add("SPICE_LIMIT")
        if blocks:
            if match:
                restrictions.update(blocks)
            continue
        total = qty * dish.price
        alternatives.append(total)
        if total <= cap:
            names.add(store.name)
        if match:
            prices.append(total)

    report.minimum_total = min(prices, default=None)
    report.alternative_minimum = min(alternatives, default=None)
    if not matched:
        report.reasons.append("MISSING_RESTAURANT" if body.restaurant else "NO_LOCAL_MATCH")
        if body.restaurant:
            report.similar_restaurant = nearby_name(query, names)
    elif not opened:
        report.reasons.append("RESTAURANT_CLOSED")
    elif not prices:
        report.reasons.extend(sorted(restrictions))
    floor = report.minimum_total or report.alternative_minimum
    if floor and floor > cap:
        report.reasons.append("BUDGET_LIMIT")
    return report


def explain(report, target):
    reasons = report["reasons"]
    city = report["city"]
    qty = report["portions"]
    cap = report["available"]
    parts = []
    if "MISSING_RESTAURANT" in reasons:
        parts.append(f'I couldn’t find “{target}” in {city}.')
    elif "NO_LOCAL_MATCH" in reasons:
        parts.append(f'I couldn’t find “{target}” on menus in {city}.')
    elif "RESTAURANT_CLOSED" in reasons:
        parts.append(f'Only closed restaurants match “{target}” in {city}.')
    checks = {"ALLERGEN_CONFLICT": "allergen exclusions", "UNVERIFIED_ALLERGENS": "allergen information",
              "DIET_CONFLICT": "diet", "SPICE_LIMIT": "spice level", "ETA_LIMIT": "delivery time"}
    blocked = [label for code, label in checks.items() if code in reasons]
    if blocked:
        parts.append(f'No “{target}” option passed all checks for ' + ", ".join(blocked) + ".")
    if "BUDGET_LIMIT" in reasons:
        floor = report["minimum_total"] or report["alternative_minimum"]
        label = "The lowest matching price" if report["minimum_total"] else "The cheapest eligible alternative"
        portions = "portion" if qty == 1 else "portions"
        parts.append(f"{label} for {qty} {portions} is ₹{floor}. You have ₹{cap} available.")
    if report.get("similar_restaurant"):
        parts.append(f'A similar name is {report["similar_restaurant"]}.')
    return " ".join(parts)


def alternative_rank(dish, words, restaurant):
    title = set(re.findall(r"\w+", dish["name"].casefold()))
    cuisine = set(dish.get("cuisine", "").casefold().split())
    return (0 if restaurant and dish.get("restaurant") == restaurant else 1,
            -len(words & title), -len(words & cuisine),
            dish["price"], dish["eta_minutes"], dish["dish_id"])
