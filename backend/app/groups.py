"""Short-lived shared drafts. Membership and edits serialize on one draft row."""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from types import SimpleNamespace
from uuid import UUID

from pydantic import Field
from sqlalchemy import func, select

from .cart import CartError, Command, DishId, Version, snapshot
from .checkout import Place, commit_order, issue_preview, quote
from .models import Address, Dish, GroupDraft, User


class Invitation(Command):
    invite: str = Field(min_length=32, max_length=80)


class Revision(Command):
    version: Version


class Edit(Revision):
    dish_id: DishId
    quantity: int = Field(strict=True, ge=0, le=99)


class Submit(Place):
    version: Version


def now(db):
    return db.scalar(select(func.clock_timestamp()))


def city(db, uid):
    return db.scalar(select(Address.city).where(Address.user_id == uid, Address.is_default.is_(True)))


def member(label):
    return {"label": label, "items": {}}


def create(db, uid):
    invite = token_urlsafe(32)
    draft = GroupDraft(host_id=uid, city=city(db, uid), expires_at=now(db) + timedelta(hours=2),
                       invite_hash=sha256(invite.encode()).hexdigest(),
                       members={str(uid): member("Host")})
    db.add(draft)
    db.flush()
    result = summary(db, draft, uid)
    db.commit()
    return {**result, "invite": invite}


def available(db, draft):
    if draft is None:
        raise CartError("GROUP_NOT_FOUND", 404)
    if draft.expires_at <= now(db):
        raise CartError("GROUP_EXPIRED", 410)
    if draft.order_id:
        raise CartError("GROUP_ALREADY_ORDERED")


def join(db, uid, invite):
    draft = db.scalar(select(GroupDraft).where(
        GroupDraft.invite_hash == sha256(invite.encode()).hexdigest()).with_for_update())
    available(db, draft)
    if str(uid) not in draft.members:
        if city(db, uid) != draft.city:
            raise CartError("CHANGE_CITY_TO_" + draft.city.upper())
        if len(draft.members) >= 12:
            raise CartError("GROUP_FULL")
        draft.members = {**draft.members, str(uid): member(f"Guest {len(draft.members)}")}
        draft.version += 1
    result = summary(db, draft, uid)
    db.commit()
    return result


def load(db, gid, uid, version=None, host=False):
    draft = db.get(GroupDraft, gid, with_for_update=version is not None)
    if not draft or str(uid) not in draft.members:
        raise CartError("GROUP_NOT_FOUND", 404)
    if host and draft.host_id != uid:
        raise CartError("HOST_ONLY", 403)
    if version is not None:
        available(db, draft)
        if draft.version != version:
            raise CartError("STALE_GROUP")
    return draft


def summary(db, draft, uid):
    if draft.expires_at <= now(db):
        raise CartError("GROUP_EXPIRED", 410)
    ids = {dish for person in draft.members.values() for dish in person["items"]}
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(ids)))}
    people = []
    for key, person in draft.members.items():
        items = [dict(dish_id=k, name=dishes[k].name, quantity=q, price=dishes[k].price,
                      allergens=dishes[k].allergens, veg_type=dishes[k].veg_type)
                 for k, q in person["items"].items()]
        people.append(dict(label=person["label"], mine=key == str(uid), items=items,
                           subtotal=sum(i["quantity"] * i["price"] for i in items)))
    people.sort(key=lambda p: (p["label"] != "Host", p["label"]))
    return dict(id=draft.id, host=uid == draft.host_id, city=draft.city, version=draft.version,
                expires_at=draft.expires_at, ordered=draft.order_id is not None, people=people,
                total=sum(p["subtotal"] for p in people))


def validate(db, draft, *, checkout=False):
    quantities = Counter()
    ids = sorted(UUID(k) for k, p in draft.members.items() if p["items"] or k == str(draft.host_id))
    if checkout:
        # Keep profile, location and current prices stable through the final order write.
        for model, key in ((User, User.id), (Address, Address.user_id)):
            db.scalars(select(model).where(key.in_(ids)).order_by(key)
                       .with_for_update(read=True).execution_options(populate_existing=True)).all()
    for person in draft.members.values():
        quantities.update(person["items"])
    if max(quantities.values(), default=0) > 99:
        raise CartError("INVALID_QUANTITY")
    if checkout:
        rows = {k: SimpleNamespace(quantity=q) for k, q in quantities.items()}
        basket, address = quote(db, draft.host_id, SimpleNamespace(version=draft.version, max_total=None), rows)
    else:
        basket = snapshot(db, draft.host_id, quantities, None, draft.version)
        if basket.blocked_reasons:
            raise CartError("GROUP_PROFILE_OR_BUDGET_CONFLICT")
    for uid in ids:
        lines = draft.members[str(uid)]["items"]
        if city(db, uid) != draft.city or (lines and not snapshot(db, uid, lines, None, draft.version).eligible):
            raise CartError("GROUP_PROFILE_OR_BUDGET_CONFLICT")
    if checkout:
        address["group_id"] = str(draft.id)
        return basket, address


def edit(db, gid, uid, body):
    draft = load(db, gid, uid, body.version)
    person = draft.members[str(uid)]
    items = dict(person["items"])
    old = items.get(body.dish_id, 0)
    if body.quantity:
        if not db.get(Dish, body.dish_id):
            raise CartError("DISH_NOT_FOUND", 404)
        items[body.dish_id] = body.quantity
    elif not items.pop(body.dish_id, None):
        raise CartError("ITEM_NOT_FOUND", 404)
    draft.members = {**draft.members, str(uid): {**person, "items": items}}
    draft.version += 1
    if body.quantity > old:
        validate(db, draft)
    result = summary(db, draft, uid)
    db.commit()
    return result


def checkout(db, gid, uid, body):
    draft = load(db, gid, uid, body.version, host=True)
    basket, address = validate(db, draft, checkout=True)
    available(db, draft)
    if isinstance(body, Submit):
        return commit_order(db, uid, body, basket, address, group=draft)
    return issue_preview(db, uid, basket, address)
