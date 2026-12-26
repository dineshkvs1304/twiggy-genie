"""Exercise all sixteen tools over Streamable HTTP on the Twiggy simulator."""
import asyncio
import os
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = os.environ.get("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
            "preview_order", "place_order", "track_order", "cancel_order"}


def check(value, message):
    if not value:
        raise RuntimeError(message)


@asynccontextmanager
async def client(*, city="Bengaluru", diet="veg", allergens=("peanut",), budget=3000):
    async with httpx.AsyncClient(base_url=BASE, trust_env=False, timeout=90) as http:
        r = await http.post("/api/eval/token", json=dict(
            city=city, diet=diet, allergens=list(allergens), budget=budget))
        http.headers["Authorization"] = "Bearer " + r.raise_for_status().json()["token"]
        try:
            async with streamable_http_client(BASE + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield http, session
        finally:
            await http.post("/api/auth/logout")


async def call(session, tool, error=None, **data):
    result = await session.call_tool(tool, data)
    if error:
        check(result.isError and error in str(result.content), f"{tool}: expected {error}")
        return
    if result.isError:
        raise RuntimeError(f"{tool}: {str(result.content)[:200]}")
    check(result.structuredContent is not None, f"{tool}: missing structured output")
    return result.structuredContent


async def run():
    async with client() as (http, a), client() as (_, b):
        tools = (await a.list_tools()).tools
        check(REQUIRED <= {t.name for t in tools}, "Required tools missing")
        check(all(t.inputSchema and t.outputSchema for t in tools), "Missing schema")
        print(f"PASS | {len(tools)} tools, 8 mandatory, typed inputs and outputs")
        info = await call(a, "explain_availability", request={"query": "masala dosa", "quantity": 2, "budget": 1})
        check("BUDGET_LIMIT" in info["reasons"] and info["minimum_total"] > 1, "Minimum price")
        empty = await call(a, "view_cart")
        await call(a, "add_bundle", "ALLERGEN_CONFLICT", quantities={"D0009": 1, "D0010": 1},
                   expected_version=empty["version"])
        check(await call(a, "view_cart") == empty, "Rejected bundle partially applied")
        recommendations = await call(a, "get_recommendations")
        check(not recommendations["enabled"] and recommendations["usual"] is None, "Guest memory")
        search = await call(a, "search_restaurants", min_spice=3, max_eta=30, max_price=300)
        check(search["total"] > 0, "No eligible restaurants")
        menu = await call(a, "get_menu", restaurant_id="R001")
        check(len(menu["dishes"]) == 25, "Incomplete menu")
        await call(a, "add_to_cart", "ALLERGEN_CONFLICT", dish_id="D0010")
        await call(a, "add_to_cart", "DIET_CONFLICT", dish_id="D0002")
        await call(a, "add_to_cart", "BUDGET_EXCEEDED", dish_id="D0009", quantity=2, max_total=300)
        first = await call(a, "add_to_cart", dish_id="D0009")
        check((await http.get("/api/cart")).json() == first, "REST and MCP differ")
        left, right = await asyncio.gather(call(a, "view_cart"), call(b, "view_cart"))
        check(left["total"] == 228 and right["total"] == 0, "User isolation failed")
        print("PASS | Search, menu, diet, allergen, budget, shared REST cart and isolation")
        edited = await call(a, "update_cart", dish_id="D0009", quantity=2, expected_version=first["version"])
        swapped = await call(a, "replace_cart_item", dish_id="D0009", replacement_id="D0001",
                             expected_version=edited["version"])
        check(swapped["total"] == 686, "Wrong replacement total")
        extra = await call(a, "add_to_cart", dish_id="D0009")
        await call(a, "keep_cart_item", "STALE_CART", dish_id="D0001", expected_version=swapped["version"])
        swapped = await call(a, "keep_cart_item", dish_id="D0001", expected_version=extra["version"])
        check(len(swapped["items"]) == 1 and swapped["item_count"] == 2, "Keep lost the selected quantity")
        preview = await call(a, "preview_order")
        await call(a, "remove_from_cart", dish_id="D0001", expected_version=swapped["version"])
        await call(a, "add_to_cart", dish_id="D0009")
        await call(a, "place_order", "INVALID_CONFIRMATION", confirmation_id=preview["confirmation_id"])
        preview = await call(a, "preview_order")
        cid = preview["confirmation_id"]
        await call(b, "add_to_cart", dish_id="D0009")
        await call(b, "place_order", "INVALID_CONFIRMATION", confirmation_id=cid)
        order = await call(a, "place_order", confirmation_id=cid)
        await call(a, "place_order", "INVALID_CONFIRMATION", confirmation_id=cid)
        oid = order["order_id"]
        await call(b, "track_order", "ORDER_NOT_FOUND", order_id=oid)
        await call(b, "cancel_order", "ORDER_NOT_FOUND", order_id=oid)
        check((await call(a, "track_order", order_id=oid))["total"] == 228, "Receipt mismatch")
        check((await call(a, "cancel_order", order_id=oid))["status"] == "CANCELLED", "Cancel failed")
        restored = await call(a, "reorder", order_id=oid)
        check(restored["total"] == 228, "Reorder failed")
        print("PASS | Edits, stale and foreign previews, checkout, replay, tracking, cancel and reorder")
        await call(a, "remove_from_cart", dish_id="D0009", expected_version=restored["version"])
        await call(a, "add_to_cart", dish_id="D1354", quantity=21)
        preview = await call(a, "preview_order")
        pending = await call(a, "place_order", confirmation_id=preview["confirmation_id"])
        check(pending["status"] == "HIGH_VALUE_CONFIRMATION_REQUIRED", "Second approval missing")
        final = await call(a, "place_order", confirmation_id=pending["confirmation_id"],
                           acknowledge_high_value=True)
        check(final["status"] == "PLACED" and final["total"] == 2100, "High value checkout failed")
        print("PASS | INR 2100 required two approvals")


if __name__ == "__main__":
    asyncio.run(run())
