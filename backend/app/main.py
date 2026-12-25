from fastapi.staticfiles import StaticFiles
import asyncio
from uuid import UUID
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from . import groups, orders, mcp_server, genie_api, genie_stream, recommendations
from typing import Annotated
from fastapi import Query, Request, Response
from .discovery import Filters, discover
from functools import lru_cache
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .limits import CachePolicy, check_guest_limit, password_check
from .auth_key import signing_key
from .cart import Add, Basket, CartError, Replace, SetQuantity, change, view_cart
from .checkout import AdditionalApproval, Place, Preview, Receipt, place_order, preview_order
from .database import ROOT, engine
from .menu import Menu, MenuItem, RestaurantInfo, alternatives, dish_menu, get_menu
from .models import Address, Cart, CartItem, Restaurant, User
from .profiles import Credentials, Profile, Signup
from .sessions import issue, resolve

app = FastAPI(title="Twiggy Genie", version="0.12.0", lifespan=mcp_server.lifespan)
app.add_middleware(CachePolicy)
app.router.routes.append(mcp_server.route)
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


def database():
    with Session(engine()) as db:
        yield db


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # The default input field can contain passwords or the entire request.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": e["loc"], "type": e["type"]} for e in exc.errors()
    ]})


def authenticated(credentials=Depends(bearer), db=Depends(database), key=Depends(signing_key)):
    session = resolve(db, credentials.credentials, key) if credentials else None
    if not session:
        raise HTTPException(401, "Invalid or expired session", headers={"WWW-Authenticate": "Bearer"})
    return session


@app.get("/health")
def health(response: Response, db=Depends(database)):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Twiggy-Version"] = app.version
    db.execute(text("SELECT 1 FROM login_sessions LIMIT 1"))
    return {"status": "ok"}


def register(db, profile, key, email=None, password_hash=None):
    user = User(email=email, password_hash=password_hash)
    address = Address(label="Home", is_default=True)
    profile.apply(user, address)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(409, "Email already registered") from exc
        raise
    address.user_id = user.id
    db.add_all([address, Cart(user_id=user.id)])
    return issue(db, user.id, key)


@app.post("/api/eval/token")
def eval_token(body: Profile, request: Request, db=Depends(database), key=Depends(signing_key)):
    check_guest_limit(request)
    return register(db, body, key)


@app.post("/api/auth/signup", status_code=201)
def signup(body: Signup, db=Depends(database), key=Depends(signing_key)):
    with password_check(body.email):
        digest = hasher.hash(body.password)
    return register(db, body, key, body.email.casefold(), digest)


@lru_cache(maxsize=1)
def dummy_hash():
    return hasher.hash(token_urlsafe(32))


@app.post("/api/auth/login")
def login(body: Credentials, db=Depends(database), key=Depends(signing_key)):
    with password_check(body.email):
        user = db.scalar(select(User).where(User.email == body.email.casefold()))
        try:
            hasher.verify(user.password_hash if user else dummy_hash(), body.password)
        except VerifyMismatchError:
            raise HTTPException(401, "Invalid credentials") from None
        if user is None:
            raise HTTPException(401, "Invalid credentials")
        if hasher.check_needs_rehash(user.password_hash):
            user.password_hash = hasher.hash(body.password)
    return issue(db, user.id, key)


@app.post("/api/auth/logout")
def logout(session=Depends(authenticated), db=Depends(database)):
    db.delete(session)
    db.commit()
    return {"ok": True}


def account(db, uid):
    user = db.get(User, uid)
    address = db.execute(select(Address).where(
        Address.user_id == uid, Address.is_default.is_(True)
    )).scalar_one()
    return user, address


def summary(user, address):
    return dict(id=user.id, email=user.email, diet=user.diet, allergens=user.allergens,
                budget=user.budget, city=address.city, address=address.address,
                lat=address.lat, lng=address.lng)


@app.get("/api/profile")
def profile(session=Depends(authenticated), db=Depends(database)):
    return summary(*account(db, session.user_id))


@app.put("/api/profile")
def replace_profile(body: Profile, session=Depends(authenticated), db=Depends(database)):
    uid = session.user_id
    cart = db.get(Cart, uid, with_for_update=True)
    if db.scalar(select(CartItem.dish_id).where(CartItem.user_id == uid).limit(1)):
        raise HTTPException(409, "Empty your cart before replacing your profile")
    user, address = account(db, uid)
    body.apply(user, address)
    cart.version += 1
    cart.max_total = None
    result = summary(user, address)
    db.commit()
    return result


@app.get("/api/restaurants")
def search_restaurants(filters: Annotated[Filters, Query()], session=Depends(authenticated),
                       db=Depends(database)):
    """Search open restaurants. Price and ETA limits apply to each matching dish."""
    user, address = account(db, session.user_id)
    return discover(db, user, address, filters)


@app.get("/api/restaurants/{restaurant_id}")
def restaurant_details(restaurant_id: str, session=Depends(authenticated),
                       db=Depends(database)) -> RestaurantInfo:

    row = db.get(Restaurant, restaurant_id)
    if row is None:
        raise HTTPException(404, "Restaurant not found")
    return RestaurantInfo.model_validate(row)


@app.get("/api/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, session=Depends(authenticated), db=Depends(database)) -> Menu:
    menu = get_menu(db, *account(db, session.user_id), restaurant_id)
    if menu is None:
        raise HTTPException(404, "Restaurant not found")
    return menu


def selected_dish(dish_id: str, session=Depends(authenticated), db=Depends(database)):
    target, candidates = dish_menu(db, *account(db, session.user_id), dish_id)
    if target is None:
        raise HTTPException(404, "Dish not found")
    return target, candidates


@app.get("/api/dishes/{dish_id}")
def dish_details(selection=Depends(selected_dish)) -> MenuItem:
    return selection[0]


@app.get("/api/dishes/{dish_id}/alternatives")
def replacements(less_spicy: bool = False, max_price: int | None = Query(None, ge=1),
                 limit: int = Query(3, ge=1, le=10),
                 selection=Depends(selected_dish)) -> list[MenuItem]:
    return alternatives(*selection, less_spicy, max_price)[:limit]


@app.exception_handler(CartError)
async def cart_error(request, exc: CartError):
    return JSONResponse(status_code=exc.status, content={"error": exc.code})


@app.get("/api/cart")
def read_cart(session=Depends(authenticated), db=Depends(database)) -> Basket:
    return view_cart(db, session.user_id)


@app.post("/api/cart/items")
def add_item(body: Add, session=Depends(authenticated), db=Depends(database)) -> Basket:
    return change(db, session.user_id, "add", **body.model_dump())


@app.put("/api/cart/items/{dish_id}")
def set_quantity(dish_id: str, body: SetQuantity, session=Depends(authenticated),
                 db=Depends(database)) -> Basket:
    return change(db, session.user_id, "set", dish_id=dish_id, **body.model_dump())


@app.post("/api/cart/items/{dish_id}/replace")
def replace_item(dish_id: str, body: Replace, session=Depends(authenticated),
                 db=Depends(database)) -> Basket:
    return change(db, session.user_id, "replace", dish_id=dish_id, **body.model_dump())


@app.delete("/api/cart/items/{dish_id}")
def remove_item(dish_id: str, expected_version: Annotated[int, Query(ge=0)],
                session=Depends(authenticated), db=Depends(database)) -> Basket:
    return change(db, session.user_id, "remove", dish_id=dish_id, expected_version=expected_version)


@app.delete("/api/cart")
def clear_cart(expected_version: Annotated[int, Query(ge=0)], session=Depends(authenticated),
               db=Depends(database)) -> Basket:
    return change(db, session.user_id, "clear", expected_version=expected_version)


@app.post("/api/orders/preview")
def preview(response: Response, session=Depends(authenticated), db=Depends(database)) -> Preview:
    response.headers["Cache-Control"] = "no-store"
    return preview_order(db, session.user_id)


@app.post("/api/orders", status_code=201, responses={202: {"model": AdditionalApproval}})
def checkout(body: Place, response: Response, session=Depends(authenticated),
             db=Depends(database)) -> Receipt | AdditionalApproval:
    response.headers["Cache-Control"] = "no-store"
    result = place_order(db, session.user_id, body)
    if isinstance(result, AdditionalApproval):
        response.status_code = 202
    return result


@app.get("/api/orders")
def list_orders(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                session=Depends(authenticated), db=Depends(database)) -> list[orders.Progress]:
    return orders.history(db, session.user_id, limit, offset)


@app.get("/api/orders/{order_id}")
def receipt(order_id: UUID, session=Depends(authenticated), db=Depends(database)) -> orders.Details:
    return orders.details(db, session.user_id, order_id)


@app.get("/api/orders/{order_id}/track")
def tracking(order_id: UUID, session=Depends(authenticated), db=Depends(database)) -> orders.Progress:
    return orders.track_order(db, session.user_id, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: UUID, body: orders.Cancel | None = None, session=Depends(authenticated),
           db=Depends(database)) -> orders.Progress:
    return orders.cancel_order(db, session.user_id, order_id, body.reason if body else "")


@app.post("/api/orders/{order_id}/reorder")
def restore_cart(order_id: UUID, session=Depends(authenticated), db=Depends(database)) -> Basket:
    return orders.reorder(db, session.user_id, order_id)


def read_event(order_id, credentials, key):
    # Release the connection between polls. Recheck logout and expiry on each read.
    with Session(engine()) as db:
        session = authenticated(credentials, db, key)
        return orders.track_order(db, session.user_id, order_id)


@app.get("/api/orders/{order_id}/events", response_class=StreamingResponse)
def events(order_id: UUID, credentials=Depends(bearer), key=Depends(signing_key)):
    initial = read_event(order_id, credentials, key)

    async def stream():
        current = initial
        previous = None
        while True:
            if current.status != previous:
                yield f"event: status\ndata: {current.model_dump_json()}\n\n"
                previous = current.status
            if current.status in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(1)
            try:
                current = await run_in_threadpool(read_event, order_id, credentials, key)
            except (HTTPException, CartError):
                return

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/genie/chat")
async def genie_chat(body: genie_api.Message, credentials=Depends(bearer), key=Depends(signing_key)):
    return await genie_api.chat(body.message, credentials.credentials if credentials else None, key)


@app.post("/api/genie/stream", response_class=StreamingResponse)
async def stream_genie(body: genie_api.Message, credentials=Depends(bearer), key=Depends(signing_key)):
    return await genie_stream.stream(body.message, credentials.credentials if credentials else None, key)


@app.get("/api/recommendations", response_model=recommendations.Recommendations)
def recommendations_for_me(response: Response, session=Depends(authenticated), db=Depends(database)):
    response.headers["Cache-Control"] = "private, no-store"
    return recommendations.recommend(db, session.user_id)


@app.post("/api/preferences/memory", response_model=recommendations.Recommendations)
def memory(body: recommendations.MemoryAction, response: Response,
           session=Depends(authenticated), db=Depends(database)):
    user_id = session.user_id
    recommendations.configure(db, user_id, body.action)
    response.headers["Cache-Control"] = "private, no-store"
    return recommendations.recommend(db, user_id)


@app.post("/api/groups", status_code=201)
def create_group(response: Response, session=Depends(authenticated), db=Depends(database)):
    response.headers["Cache-Control"] = "no-store"
    return groups.create(db, session.user_id)


@app.post("/api/groups/join")
def join_group(body: groups.Invitation, session=Depends(authenticated), db=Depends(database)):
    return groups.join(db, session.user_id, body.invite)


@app.get("/api/groups/{gid}")
def read_group(gid: UUID, response: Response, session=Depends(authenticated), db=Depends(database)):
    response.headers["Cache-Control"] = "private, no-store"
    uid = session.user_id
    return groups.summary(db, groups.load(db, gid, uid), uid)


@app.put("/api/groups/{gid}/items")
def edit_group(gid: UUID, body: groups.Edit, session=Depends(authenticated), db=Depends(database)):
    return groups.edit(db, gid, session.user_id, body)


@app.post("/api/groups/{gid}/preview")
def group_preview(gid: UUID, body: groups.Revision, response: Response,
                  session=Depends(authenticated), db=Depends(database)):
    response.headers["Cache-Control"] = "no-store"
    return groups.checkout(db, gid, session.user_id, body)


@app.post("/api/groups/{gid}/orders")
def group_place(gid: UUID, body: groups.Submit, response: Response,
                session=Depends(authenticated), db=Depends(database)):
    response.headers["Cache-Control"] = "no-store"
    result = groups.checkout(db, gid, session.user_id, body)
    response.status_code = 202 if isinstance(result, AdditionalApproval) else 201
    return result


# Mount last so API, MCP and documentation routes keep their precedence.

app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="storefront")
