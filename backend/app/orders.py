"""Simulated delivery times are derived from PostgreSQL timestamps."""
from datetime import datetime, timedelta
from math import ceil
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .cart import CartError, Command, locked_cart
from .checkout import quote
from .models import CartItem, Dish, Order, OrderItem

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
STAGE_SECONDS = 10


class Cancel(Command):
    reason: str = Field(default="", max_length=240)


class Event(BaseModel):
    status: str
    at: datetime


class Progress(BaseModel):
    order_id: UUID
    status: str
    total: int
    created_at: datetime
    timeline: list[Event]
    remaining_seconds: int
    cancellable: bool
    simulated: bool = True


class ReceiptLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class Details(Progress):
    items: list[ReceiptLine]
    delivery_address: dict
    cancellation_reason: str | None


def progress(order, now):
    end = order.cancelled_at or now
    elapsed = max(0, (end - order.created_at).total_seconds())
    index = min(int(elapsed // STAGE_SECONDS), len(STAGES) - 1)
    events = [Event(status=status, at=order.created_at + timedelta(seconds=i * STAGE_SECONDS))
              for i, status in enumerate(STAGES[:index + 1])]
    if order.cancelled_at:
        events.append(Event(status="CANCELLED", at=order.cancelled_at))
    duration = STAGE_SECONDS * (len(STAGES) - 1)
    remaining = 0 if order.cancelled_at else max(0, ceil(duration - elapsed))
    return Progress(order_id=order.id, status=events[-1].status, total=order.total,
                    created_at=order.created_at, timeline=events, remaining_seconds=remaining,
                    cancellable=not order.cancelled_at and index < STAGES.index("OUT_FOR_DELIVERY"))


def owned(db, uid, oid, *, lock=False):
    stmt = select(Order).where(Order.user_id == uid, Order.id == oid)
    if lock:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt.execution_options(populate_existing=True))
    if row is None:
        raise CartError("ORDER_NOT_FOUND", 404)
    return row


def track_order(db, uid, oid):
    row = owned(db, uid, oid)
    return progress(row, db.scalar(select(func.clock_timestamp())))


def history(db, uid, limit, offset):
    rows = db.scalars(select(Order).where(Order.user_id == uid)
                      .order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).offset(offset)).all()
    now = db.scalar(select(func.clock_timestamp()))
    return [progress(row, now) for row in rows]


def details(db, uid, oid):
    row = owned(db, uid, oid)
    state = progress(row, db.scalar(select(func.clock_timestamp())))
    query = select(OrderItem, Dish.name).join(Dish).where(
        OrderItem.order_id == oid).order_by(Dish.id)
    lines = [ReceiptLine(dish_id=i.dish_id, name=name, unit_price=i.unit_price,
                         quantity=i.quantity, line_total=i.unit_price * i.quantity)
             for i, name in db.execute(query)]
    return Details(**state.model_dump(), items=lines, delivery_address=row.delivery_address,
                   cancellation_reason=row.cancellation_reason)


def cancel_order(db, uid, oid, reason=""):
    row = owned(db, uid, oid, lock=True)
    now = db.scalar(select(func.clock_timestamp()))
    state = progress(row, now)
    if row.cancelled_at:
        return state
    if not state.cancellable:
        raise CartError("CANCELLATION_UNAVAILABLE")
    row.cancelled_at = now
    row.cancellation_reason = reason.strip() or None
    result = progress(row, now)
    db.commit()
    return result


def reorder(db, uid, oid):
    owned(db, uid, oid)
    cart, rows = locked_cart(db, uid)
    if rows:
        raise CartError("CART_NOT_EMPTY")
    lines = db.scalars(select(OrderItem).where(OrderItem.order_id == oid))
    quantities = {line.dish_id: line for line in lines}
    # Reuse the locked checkout validation, including current prices and user preferences.
    basket, _ = quote(db, uid, cart, quantities)
    for key, line in quantities.items():
        db.add(CartItem(user_id=uid, dish_id=key, quantity=line.quantity))
    cart.version += 1
    basket.version = cart.version
    db.commit()
    return basket
