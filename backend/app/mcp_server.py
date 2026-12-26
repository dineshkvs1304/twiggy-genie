"""Stateless Streamable HTTP adapter for the existing commerce services."""
import os
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import orders, recommendations, recovery
from .auth_key import signing_key
from .cart import Add, Basket, Bundle, CartError, Command, DishId, Replace, SetQuantity, Version, change, view_cart
from .checkout import AdditionalApproval, Place, Preview, Receipt, place_order, preview_order
from .database import engine
from .discovery import Filters, discover, distance_km, travel_minutes
from .menu import Menu, get_menu
from .models import Address, Dish, Restaurant, User
from .sessions import resolve


class MenuRequest(Command):
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")


class Edit(SetQuantity):
    dish_id: DishId


class Swap(Replace):
    dish_id: DishId


class LineTarget(Command):
    dish_id: DishId
    expected_version: Version


class OrderRequest(Command):
    order_id: UUID


class CancelRequest(OrderRequest):
    reason: str = Field(default="", max_length=240)


class Match(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    rating: float
    prep_minutes: int
    eta_minutes: int


class RestaurantMatch(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    distance_km: float
    eta_minutes: int
    min_price: int
    matching_dishes: list[Match]


class Results(BaseModel):
    total: int
    effective_max_price: int
    restaurants: list[RestaurantMatch]


def output_schema(model):
    return model.model_json_schema(mode="serialization")


# Both checkout responses have a top-level object. Keep that constraint explicit for MCP.
placement = {"type": "object", "oneOf": [output_schema(Receipt), output_schema(AdditionalApproval)]}
TOOLS = {
    "explain_availability": (recovery.Explain, recovery.Availability,
                             "Read local constraints and minimum prices for a request. Does not edit the cart."),
    "get_recommendations": (recommendations.RecommendationQuery, recommendations.Recommendations,
                            "Read eligible meal suggestions and the current user's usual or yesterday’s last delivered items if memory is enabled."),
    "search_restaurants": (Filters, Results, "Find open local restaurants and compatible dishes. Prices in INR, ETA in minutes."),
    "get_menu": (MenuRequest, Menu, "Read all dishes. Only eligible items may be added."),
    "add_bundle": (Bundle, Basket, "Add 2 to 5 distinct dishes in one atomic, versioned cart edit."),
    "add_to_cart": (Add, Basket, "Increment quantity. Use max_total for a tighter cart budget."),
    "view_cart": (Command, Basket, "Read current cart and version before editing."),
    "preview_order": (Command, Preview, "Show the exact preview to the user. Wait for explicit approval."),
    "place_order": (Place, placement, "After approval submit confirmation_id. HIGH_VALUE_CONFIRMATION_REQUIRED is pending. Ask again and use the new ID with acknowledge_high_value=true only after a second approval."),
    "track_order": (OrderRequest, orders.Progress, "Read simulated order progress."),
    "cancel_order": (CancelRequest, orders.Progress, "Cancel an owned order before dispatch."),
    "update_cart": (Edit, Basket, "Set an item's absolute quantity using the current cart version."),
    "keep_cart_item": (LineTarget, Basket, "Keep only the specified cart line and its quantity. Requires current cart version."),
    "remove_from_cart": (LineTarget, Basket, "Remove one line using the current cart version."),
    "replace_cart_item": (Swap, Basket, "Replace a line atomically and preserve quantity."),
    "reorder": (OrderRequest, Basket, "Restore a previous order into an empty cart. Requires fresh checkout."),
}
server = Server("twiggy-genie", version="0.11.0")
identity = ContextVar("mcp_identity", default=None)


@server.list_tools()
async def list_tools():
    return [types.Tool(name=name, description=description, inputSchema=body.model_json_schema(),
                       outputSchema=result if isinstance(result, dict) else output_schema(result))
            for name, (body, result, description) in TOOLS.items()]


def dispatch(db, uid, name, body):
    if name == "get_recommendations":
        return recommendations.recommend(db, uid, yesterday=body.yesterday)
    if name in ("search_restaurants", "get_menu", "explain_availability"):
        user = db.get(User, uid)
        address = db.execute(select(Address).where(
            Address.user_id == uid, Address.is_default.is_(True))).scalar_one()
        if name == "explain_availability":
            cart = view_cart(db, uid)
            stmt = select(Restaurant, Dish).join(Dish).where(Restaurant.city == address.city)
            rows = ((r, d, d.prep_minutes + travel_minutes(distance_km(address, r)))
                    for r, d in db.execute(stmt))
            return recovery.diagnose(user, address.city, cart, body, rows)
        if name == "search_restaurants":
            return Results.model_validate(discover(db, user, address, body))
        result = get_menu(db, user, address, body.restaurant_id)
        if result is None:
            raise CartError("RESTAURANT_NOT_FOUND", 404)
        return result
    actions = {"add_bundle": "bundle", "add_to_cart": "add", "update_cart": "set",
               "keep_cart_item": "keep", "remove_from_cart": "remove", "replace_cart_item": "replace"}
    if name in actions:
        return change(db, uid, actions[name], **body.model_dump())
    if name == "view_cart":
        return view_cart(db, uid)
    if name == "preview_order":
        return preview_order(db, uid)
    if name == "place_order":
        return place_order(db, uid, body)
    operation = {"track_order": orders.track_order, "cancel_order": orders.cancel_order,
                 "reorder": orders.reorder}[name]
    extra = [body.reason] if name == "cancel_order" else []
    return operation(db, uid, body.order_id, *extra)


def execute(uid, name, arguments):
    if uid is None or name not in TOOLS:
        raise CartError("UNAUTHORIZED_OR_UNKNOWN_TOOL")
    body = TOOLS[name][0].model_validate(arguments)
    with Session(engine()) as db:
        return dispatch(db, uid, name, body).model_dump(mode="json")


@server.call_tool()
async def call_tool(name, arguments):
    try:
        return await run_in_threadpool(execute, identity.get(), name, arguments)
    except CartError as exc:
        raise ValueError(exc.code) from None
    except ValidationError:
        raise ValueError("INVALID_ARGUMENTS") from None
    except Exception:
        raise RuntimeError("COMMERCE_SERVICE_ERROR") from None


def authenticate(token):
    with Session(engine()) as db:
        session = resolve(db, token, signing_key())
        return session.user_id if session else None


def allowed(key, defaults):
    return defaults + [x.strip() for x in os.getenv(key, "").split(",") if x.strip()]


@asynccontextmanager
async def lifespan(app):
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed("MCP_ALLOWED_HOSTS", ["localhost:*", "127.0.0.1:*", "testserver"]),
        allowed_origins=allowed("MCP_ALLOWED_ORIGINS", ["http://localhost:*", "http://127.0.0.1:*"]),
    )
    manager = StreamableHTTPSessionManager(app=server, stateless=True, json_response=True,
                                          security_settings=security)
    async with manager.run():
        app.state.mcp_manager = manager
        yield


class MCPTransport:
    async def __call__(self, scope, receive, send):
        request = Request(scope)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        uid = None
        if scheme.lower() == "bearer" and token:
            uid = await run_in_threadpool(authenticate, token)
        if uid is None:
            response = JSONResponse({"error": "UNAUTHENTICATED"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
        marker = identity.set(uid)
        try:
            await request.app.state.mcp_manager.handle_request(scope, receive, send)
        finally:
            identity.reset(marker)


route = Route("/mcp", endpoint=MCPTransport(), methods=["GET", "POST", "DELETE"])
