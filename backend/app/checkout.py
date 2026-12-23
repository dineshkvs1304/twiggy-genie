"""Preview and place simulated orders. All writers lock the cart first."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from secrets import token_urlsafe
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func, select, update

from .cart import Basket, CartError, Command, locked_cart, snapshot
from .models import Address, Confirmation, Dish, Order, OrderItem, Restaurant, User

TTL = timedelta(minutes=5)


class Place(Command):
    confirmation_id: str = Field(min_length=1, max_length=128)
    acknowledge_high_value: StrictBool = False


class Preview(Basket):
    confirmation_id: str
    expires_at: datetime
    delivery_address: dict


class AdditionalApproval(BaseModel):
    status: str = "HIGH_VALUE_CONFIRMATION_REQUIRED"
    confirmation_id: str
    total: int
    expires_at: datetime


class Receipt(BaseModel):
    order_id: UUID
    total: int
    created_at: datetime
    status: str = "PLACED"
    simulated: bool = True


def quote(db, uid, cart, rows):
    if not rows:
        raise CartError("EMPTY_CART")
    # Hold the price and availability rows stable until the transaction ends.
    db.get(User, uid, with_for_update={"read": True}, populate_existing=True)
    address = db.execute(select(Address).where(
        Address.user_id == uid, Address.is_default.is_(True)
    ).with_for_update(read=True).execution_options(populate_existing=True)).scalar_one()
    db.execute(select(Dish, Restaurant).join(Restaurant).where(Dish.id.in_(rows))
               .order_by(Dish.id).with_for_update(read=True)
               .execution_options(populate_existing=True)).all()
    basket = snapshot(db, uid, {k: row.quantity for k, row in rows.items()},
                      cart.max_total, cart.version)
    if basket.blocked_reasons:
        raise CartError(basket.blocked_reasons[0])
    destination = dict(city=address.city, address=address.address, lat=address.lat, lng=address.lng)
    return basket, destination


def digest(token, uid, basket, destination):
    # Bind the random secret to the entire preview, including individual prices.
    data = [token, str(uid), basket.model_dump(mode="json"), destination]
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def preview_order(db, uid):
    cart, rows = locked_cart(db, uid)
    basket, address = quote(db, uid, cart, rows)
    return issue_preview(db, uid, basket, address)


def issue_preview(db, uid, basket, address):
    now = db.scalar(select(func.clock_timestamp()))
    db.execute(update(Confirmation).where(
        Confirmation.user_id == uid, Confirmation.consumed_at.is_(None)
    ).values(consumed_at=now))
    token = token_urlsafe(32)
    expiry = now + TTL
    db.add(Confirmation(token_hash=digest(token, uid, basket, address), user_id=uid,
                        cart_version=basket.version, total=basket.total, expires_at=expiry))
    result = Preview(**basket.model_dump(), confirmation_id=token, expires_at=expiry,
                     delivery_address=address)
    db.commit()
    return result


def place_order(db, uid, request: Place):
    cart, rows = locked_cart(db, uid)
    if not rows:
        raise CartError("INVALID_CONFIRMATION")
    basket, address = quote(db, uid, cart, rows)
    return commit_order(db, uid, request, basket, address, personal=(cart, rows))


def commit_order(db, uid, request, basket, address, *, personal=None, group=None):
    # The caller holds the relevant draft lock and has just revalidated the quote.
    if (personal is None) == (group is None):
        raise ValueError("Expected one checkout source")
    key = digest(request.confirmation_id, uid, basket, address)
    confirmation = db.get(Confirmation, key, with_for_update=True, populate_existing=True)
    now = db.scalar(select(func.clock_timestamp()))
    if (confirmation is None or confirmation.user_id != uid or confirmation.consumed_at
            or confirmation.expires_at <= now or confirmation.cart_version != basket.version
            or confirmation.total != basket.total):
        raise CartError("INVALID_CONFIRMATION")
    if basket.requires_high_value_ack:
        if not request.confirmation_id.startswith("high."):
            if request.acknowledge_high_value:
                raise CartError("PREMATURE_HIGH_VALUE_ACK")
            # Rotate the secret after normal approval. Keep the original deadline.
            second = "high." + token_urlsafe(32)
            confirmation.token_hash = digest(second, uid, basket, address)
            pending = AdditionalApproval(confirmation_id=second, total=basket.total,
                                         expires_at=confirmation.expires_at)
            db.commit()
            return pending
        if not request.acknowledge_high_value:
            raise CartError("HIGH_VALUE_CONFIRMATION_REQUIRED")
    confirmation.consumed_at = now
    order = Order(user_id=uid, confirmation_hash=key, total=basket.total,
                  delivery_address=address, created_at=now)
    db.add(order)
    db.flush()
    for item in basket.items:
        db.add(OrderItem(order_id=order.id, dish_id=item.dish_id,
                         unit_price=item.price, quantity=item.quantity))
    if group is not None:
        group.order_id = order.id
        group.version += 1
    else:
        cart, rows = personal
        for row in rows.values():
            db.delete(row)
        cart.version += 1
        cart.max_total = None
    receipt = Receipt(order_id=order.id, total=order.total, created_at=order.created_at)
    db.commit()
    return receipt
