"""Serialize mutations on the cart row, including when the cart has no lines."""
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .discovery import distance_km, travel_minutes
from .policy import basket_blocks
from .menu import MenuItem, describe
from .models import Address, Cart, CartItem, Dish, Restaurant, User

Quantity = Annotated[int, Field(strict=True, ge=1, le=99)]
Version = Annotated[int, Field(strict=True, ge=0)]
DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Add(Command):
    dish_id: DishId
    quantity: Quantity = 1
    max_total: Annotated[int, Field(strict=True, ge=1, le=100000)] | None = None
    expected_version: Version | None = None


class Bundle(Command):
    quantities: dict[DishId, Quantity] = Field(min_length=2, max_length=5)
    max_total: Annotated[int, Field(strict=True, ge=1, le=100000)] | None = None
    expected_version: Version


class SetQuantity(Command):
    quantity: Quantity
    max_total: Annotated[int, Field(strict=True, ge=1, le=100000)] | None = None
    expected_version: Version


class Replace(Command):
    replacement_id: DishId
    expected_version: Version


class Line(MenuItem):
    quantity: int
    line_total: int


class Basket(BaseModel):
    version: int
    items: list[Line]
    total: int
    item_count: int
    budget: int
    remaining: int
    eta_minutes: int | None
    eligible: bool
    blocked_reasons: list[str]
    requires_high_value_ack: bool
    profile_diet: str | None = None


class CartError(Exception):
    def __init__(self, code, status=409):
        super().__init__(code)
        self.code = code
        self.status = status


def snapshot(db, uid, quantities, cap, version):
    user = db.get(User, uid)
    address = db.execute(select(Address).where(
        Address.user_id == uid, Address.is_default.is_(True))).scalar_one()
    budget = min(user.budget, cap or user.budget)
    lines = []
    query = select(Dish, Restaurant).join(Restaurant).where(
        Dish.id.in_(quantities)).order_by(Dish.id)
    for dish, restaurant in db.execute(query):
        travel = None
        if address.city == restaurant.city:
            travel = travel_minutes(distance_km(address, restaurant))
        item = describe(user, restaurant, dish, travel)
        qty = quantities[dish.id]
        lines.append(Line(**item.model_dump(exclude={"eligible"}), quantity=qty,
                          line_total=dish.price * qty))
    if len(lines) != len(quantities):
        raise CartError("DISH_NOT_FOUND", 404)
    total = sum(i.line_total for i in lines)
    eta = max((i.eta_minutes for i in lines), default=None) if all(
        i.eta_minutes is not None for i in lines) else None
    reasons = basket_blocks(lines, total, budget)
    return Basket(version=version, items=lines, total=total, budget=budget,
                  remaining=budget-total, item_count=sum(quantities.values()),
                  eta_minutes=eta, eligible=not reasons, blocked_reasons=reasons,
                  requires_high_value_ack=total > 2000, profile_diet=user.diet)


def locked_cart(db, uid, *, read=False):
    cart = db.execute(select(Cart).where(Cart.user_id == uid)
                      .with_for_update(read=read).execution_options(populate_existing=True)).scalar_one()
    rows = db.scalars(select(CartItem).where(CartItem.user_id == uid)
                      .execution_options(populate_existing=True))
    return cart, {row.dish_id: row for row in rows}


def view_cart(db, uid):
    cart, rows = locked_cart(db, uid, read=True)
    return snapshot(db, uid, {k: v.quantity for k, v in rows.items()},
                    cart.max_total, cart.version)


def change(db, uid, action, *, dish_id=None, quantity=None, replacement_id=None,
           max_total=None, expected_version=None, quantities=None):
    cart, rows = locked_cart(db, uid)
    if expected_version is not None and cart.version != expected_version:
        raise CartError("STALE_CART")
    if action in ("add", "set") and (type(quantity) is not int or not 1 <= quantity <= 99):
        raise CartError("INVALID_QUANTITY", 422)
    if max_total is not None and (type(max_total) is not int or max_total <= 0):
        raise CartError("INVALID_BUDGET", 422)
    proposed = {k: v.quantity for k, v in rows.items()}
    if action in ("set", "remove", "replace", "keep") and dish_id not in rows:
        raise CartError("ITEM_NOT_FOUND", 404)
    cap = cart.max_total
    if action in ("set", "add", "bundle") and max_total is not None:
        cap = min(cap or max_total, max_total)
    if action in ("add", "bundle"):
        additions = {dish_id: quantity} if action == "add" else quantities
        for key, count in additions.items():
            proposed[key] = proposed.get(key, 0) + count
    elif action == "set":
        proposed[dish_id] = quantity
    elif action == "remove":
        del proposed[dish_id]
    elif action == "keep":
        proposed = {dish_id: proposed[dish_id]}
    elif action == "clear":
        proposed.clear()
    elif action == "replace":
        if dish_id == replacement_id:
            raise CartError("SAME_DISH", 422)
        count = proposed.pop(dish_id)
        proposed[replacement_id] = proposed.get(replacement_id, 0) + count
    else:
        raise ValueError("Unknown cart operation")
    if any(type(q) is not int or not 1 <= q <= 99 for q in proposed.values()):
        raise CartError("INVALID_QUANTITY", 422)
    if not proposed:
        cap = None
    result = snapshot(db, uid, proposed, cap, cart.version + 1)
    # Allow removal even if another restaurant has since closed.
    if action not in ("remove", "clear") and result.blocked_reasons:
        raise CartError(result.blocked_reasons[0])
    for key in rows.keys() - proposed.keys():
        db.delete(rows[key])
    for key, qty in proposed.items():
        if key in rows:
            rows[key].quantity = qty
        else:
            db.add(CartItem(user_id=uid, dish_id=key, quantity=qty))
    cart.version, cart.max_total = result.version, cap
    db.commit()
    return result
