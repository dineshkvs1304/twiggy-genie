"""Rank eligible dishes using delivered orders and the current meal in India."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select

from .cart import Command, locked_cart, view_cart
from .discovery import Filters, discover
from .models import Address, Dish, Order, OrderItem, User
from .orders import STAGES, STAGE_SECONDS

IST = timezone(timedelta(hours=5, minutes=30))
DELIVERY = timedelta(seconds=(len(STAGES) - 1) * STAGE_SECONDS)


class MemoryAction(Command):
    action: Literal["enable", "pause", "clear"]


class Pick(BaseModel):
    dish_id: str
    restaurant: str
    name: str
    quantity: int
    price: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    rating: float
    eta_minutes: int
    reason: str


class RecommendationQuery(Command):
    yesterday: bool = False


class PastLine(BaseModel):
    name: str
    quantity: int
    unit_price: int


class Recommendations(BaseModel):
    yesterday: list[PastLine] = []
    enabled: bool
    meal: str
    version: int
    usual: Pick | None
    picks: list[Pick]


def meal_at(now):
    hour = now.astimezone(IST).hour
    if 5 <= hour < 11:
        return "Breakfast", ("dosa", "idli", "upma", "poha", "paratha")
    if 11 <= hour < 16:
        return "Lunch", ("rice", "biryani", "thali", "dal", "bowl")
    if 16 <= hour < 19:
        return "Evening snacks", ("chaat", "puri", "samosa", "roll", "sandwich")
    if 19 <= hour < 23:
        return "Dinner", ("paneer", "curry", "noodles", "biryani", "roti")
    return "Late night", ("soup", "wrap", "dosa", "sandwich", "rice")


def configure(db, uid, action):
    cart, _ = locked_cart(db, uid)
    user = db.get(User, uid, with_for_update=True, populate_existing=True)
    settings = dict(user.preferences)
    if action == "clear":
        settings["history_after"] = db.scalar(select(func.clock_timestamp())).isoformat()
    else:
        settings["history_enabled"] = action == "enable"
    user.preferences = settings
    # Invalidate open previews and suggestions that may predate this decision.
    cart.version += 1
    db.commit()


def history(db, user, now):
    counts, quantities, venues = Counter(), {}, Counter()
    if not user.preferences.get("history_enabled"):
        return counts, quantities, venues
    recent = select(Order.id, Order.created_at).where(
        Order.user_id == user.id, Order.cancelled_at.is_(None),
        Order.created_at <= now - DELIVERY)
    cutoff = user.preferences.get("history_after")
    if cutoff:
        recent = recent.where(Order.created_at > datetime.fromisoformat(cutoff))
    recent = recent.order_by(Order.created_at.desc(), Order.id.desc()).limit(50).subquery()
    rows = db.execute(select(OrderItem, Dish.restaurant_id)
                      .join(recent, recent.c.id == OrderItem.order_id)
                      .join(Dish, Dish.id == OrderItem.dish_id)
                      .order_by(recent.c.created_at.desc(), recent.c.id.desc(), OrderItem.dish_id))
    visits = set()
    for item, rid in rows:
        quantities.setdefault(item.dish_id, item.quantity)
        counts[item.dish_id] += 1
        visits.add((rid, item.order_id))
    venues.update(rid for rid, _ in visits)
    return counts, quantities, venues


def yesterday_lines(db, user, now):
    if not user.preferences.get("history_enabled"):
        return []
    today = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    orders = select(Order.id).where(
        Order.user_id == user.id, Order.cancelled_at.is_(None),
        Order.created_at >= today - timedelta(days=1), Order.created_at < today,
        Order.created_at <= now - DELIVERY)
    cutoff = user.preferences.get("history_after")
    if cutoff:
        orders = orders.where(Order.created_at > datetime.fromisoformat(cutoff))
    last = orders.order_by(Order.created_at.desc(), Order.id.desc()).limit(1).scalar_subquery()
    rows = db.execute(select(OrderItem, Dish.name).join(Dish, Dish.id == OrderItem.dish_id)
                      .where(OrderItem.order_id == last).order_by(OrderItem.dish_id))
    return [PastLine(name=name, quantity=item.quantity, unit_price=item.unit_price)
            for item, name in rows]


def recommend(db, uid, *, yesterday=False):
    cart = view_cart(db, uid)
    user = db.get(User, uid)
    address = db.scalars(select(Address).where(Address.user_id == uid, Address.is_default.is_(True))).one()
    now = db.scalar(select(func.clock_timestamp()))
    meal, terms = meal_at(now)
    counts, quantities, venues = history(db, user, now)
    # Ties follow the most recent delivery, then dish ID.
    usual_id = counts.most_common(1)[0][0] if counts else None
    usual = None
    ranked = []
    groups = discover(db, user, address, Filters(limit=20))["restaurants"]
    for group in groups:
        rid = group["restaurant_id"]
        for dish in group["matching_dishes"]:
            key = dish["dish_id"]
            if dish["price"] > cart.remaining:
                continue
            meal_match = any(t in dish["name"].casefold() for t in terms)
            if counts[key]:
                reason = ("Ordered once before" if counts[key] == 1 else
                          f"Ordered {counts[key]} times before")
            elif venues[rid]:
                reason = "From a restaurant you ordered from"
            elif meal_match:
                reason = f"{meal} pick"
            else:
                reason = "Fits your profile and budget"
            pick = Pick(**dish, restaurant=group["name"], quantity=1, reason=reason)
            if key == usual_id and dish["price"] * quantities[key] <= cart.remaining:
                usual = pick.model_copy(update={"quantity": quantities[key]})
            rank = (-counts[key], -int(meal_match), -venues[rid], -dish["rating"],
                    dish["eta_minutes"], dish["price"], key)
            ranked.append((rank, pick))
    picks, seen = [], set()
    for _, pick in sorted(ranked, key=lambda pair: pair[0]):
        if pick.name.casefold() in seen:
            continue
        seen.add(pick.name.casefold())
        picks.append(pick)
        if len(picks) == 3:
            break
    return Recommendations(enabled=bool(user.preferences.get("history_enabled")),
                           meal=meal, version=cart.version, usual=usual, picks=picks,
                           yesterday=yesterday_lines(db, user, now) if yesterday else [])
