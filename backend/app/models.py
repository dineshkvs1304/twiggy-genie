from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONB, list[str]: JSONB, datetime: DateTime(timezone=True)}


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(default=list)
    budget: Mapped[int]
    preferences: Mapped[dict] = mapped_column(default=dict)
    __table_args__ = (
        CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')"),
        CheckConstraint("budget > 0"),
        CheckConstraint("(email IS NULL) = (password_hash IS NULL)"),
    )


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    city: Mapped[str]
    label: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    is_default: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        Index("one_default_address", "user_id", unique=True, postgresql_where=text("is_default")),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180"),
    )


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    cuisine: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    __table_args__ = (Index("restaurant_search", "city", "is_open", "cuisine"),)


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    allergens: Mapped[list[str]]
    price: Mapped[int]
    rating: Mapped[float]
    spice_level: Mapped[int]
    prep_minutes: Mapped[int]
    __table_args__ = (
        Index("menu_search", "restaurant_id", "veg_type", "price"),
        CheckConstraint("price > 0 AND prep_minutes > 0 AND spice_level BETWEEN 0 AND 5"),
        CheckConstraint("veg_type IN ('veg','egg','nonveg')"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'"),
    )


class Cart(Base):
    __tablename__ = "carts"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    version: Mapped[int] = mapped_column(default=0)
    max_total: Mapped[int | None]
    __table_args__ = (CheckConstraint("version >= 0 AND max_total > 0"),)


class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("carts.user_id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 99"),)


class Confirmation(Base):
    __tablename__ = "confirmations"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("carts.user_id"), index=True)
    cart_version: Mapped[int]
    total: Mapped[int]
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    __table_args__ = (UniqueConstraint("user_id", "token_hash"), CheckConstraint("total > 0"))


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    confirmation_hash: Mapped[str] = mapped_column(unique=True)
    total: Mapped[int]
    delivery_address: Mapped[dict]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    cancelled_at: Mapped[datetime | None]
    cancellation_reason: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "confirmation_hash"],
                             ["confirmations.user_id", "confirmations.token_hash"]),
        Index("order_history", "user_id", "created_at"),
        CheckConstraint("total > 0"),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    unit_price: Mapped[int]
    quantity: Mapped[int]
    __table_args__ = (CheckConstraint("unit_price > 0 AND quantity > 0"),)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    state: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class GroupDraft(Base):
    __tablename__ = "group_drafts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    host_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    invite_hash: Mapped[str] = mapped_column(unique=True)
    city: Mapped[str]
    expires_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(default=0)
    members: Mapped[dict]
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), unique=True)
