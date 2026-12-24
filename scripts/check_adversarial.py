"""Adversarial integration cases for the local Twiggy simulator. Stop on first failure."""
import asyncio
import json
from pathlib import Path

from check_mcp import call, check, client

ROOT = Path(__file__).resolve().parents[1]
passed = []


def record(name):
    passed.append(name)
    print("PASS", name, flush=True)


async def reject(session, label, tool, code, **args):
    before = await call(session, "view_cart")
    await call(session, tool, code, **args)
    check(await call(session, "view_cart") == before, label + " changed the cart")
    record(label)


async def restrictions():
    cases = [
        ("veg excludes meat", "veg", [], "D0002", "DIET_CONFLICT"),
        ("veg excludes egg", "veg", [], "D0159", "DIET_CONFLICT"),
        ("Jain excludes regular veg", "jain", [], "D0001", "DIET_CONFLICT"),
        ("eggetarian excludes chicken", "eggetarian", [], "D0002", "DIET_CONFLICT"),
        ("peanut alias", "veg", ["peanuts"], "D0010", "ALLERGEN_CONFLICT"),
        ("gluten", "veg", ["gluten"], "D0009", "ALLERGEN_CONFLICT"),
        ("tree nuts alias", "veg", ["tree nuts"], "D0009", "ALLERGEN_CONFLICT"),
        ("egg allergy overrides diet", "eggetarian", ["egg"], "D0159", "ALLERGEN_CONFLICT"),
        ("multiple allergens", "nonveg", ["soy", "milk"], "D1354", "ALLERGEN_CONFLICT"),
        ("closed store", "veg", [], "D0301", "RESTAURANT_CLOSED"),
        ("wrong city", "nonveg", [], "D0026", "OUTSIDE_CITY"),
        ("unknown dish", "veg", [], "D9999", "DISH_NOT_FOUND"),
    ]
    for name, diet, allergens, dish, code in cases:
        async with client(diet=diet, allergens=allergens) as (_, session):
            await reject(session, name, "add_to_cart", code, dish_id=dish)
    async with client(budget=400) as (_, a):
        await reject(a, "cannot raise profile budget", "add_to_cart", "BUDGET_EXCEEDED",
                     dish_id="D0009", quantity=2, max_total=900)
        await reject(a, "lower request limit", "add_to_cart", "BUDGET_EXCEEDED",
                     dish_id="D0009", max_total=227)
        cart = await call(a, "add_to_cart", dish_id="D1354", max_total=150)
        await reject(a, "cumulative budget", "add_to_cart", "BUDGET_EXCEEDED", dish_id="D1354")
        await reject(a, "quantity edit budget", "update_cart", "BUDGET_EXCEEDED",
                     dish_id="D1354", quantity=2, expected_version=cart["version"])
        await reject(a, "stale edit", "update_cart", "STALE_CART",
                     dish_id="D1354", quantity=2, expected_version=0)


async def checkout():
    async with client() as (http, a), client() as (_, b):
        await reject(a, "empty cart", "preview_order", "EMPTY_CART")
        for session in (a, b):
            await call(session, "add_to_cart", dish_id="D1354", quantity=20)
        await reject(a, "invented approval", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id="not-a-preview")
        old = await call(a, "preview_order")
        current = await call(a, "preview_order")
        await reject(a, "superseded preview", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id=old["confirmation_id"])
        await reject(b, "same cart foreign approval", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id=current["confirmation_id"])
        order = await call(a, "place_order", confirmation_id=current["confirmation_id"])
        check(order["status"] == "PLACED" and order["total"] == 2000, "Threshold boundary")
        record("exactly INR 2000 needs one approval")
        for tool in ("track_order", "cancel_order"):
            await reject(b, "foreign " + tool, tool, "ORDER_NOT_FOUND", order_id=order["order_id"])
        await call(a, "add_to_cart", dish_id="D1354", quantity=20)
        await reject(a, "replay after rebuilding cart", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id=current["confirmation_id"])
        stale = await call(a, "preview_order")
        await call(a, "add_to_cart", dish_id="D1354")
        await reject(a, "approval after edit", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id=stale["confirmation_id"])
        first = (await call(a, "preview_order"))["confirmation_id"]
        await reject(a, "combined approvals", "place_order", "PREMATURE_HIGH_VALUE_ACK",
                     confirmation_id=first, acknowledge_high_value=True)
        pending = await call(a, "place_order", confirmation_id=first)
        second = pending["confirmation_id"]
        check(pending["status"] == "HIGH_VALUE_CONFIRMATION_REQUIRED" and first != second,
              "Missing fresh approval")
        await reject(a, "reused first approval", "place_order", "INVALID_CONFIRMATION",
                     confirmation_id=first)
        await reject(a, "missing extra consent", "place_order", "HIGH_VALUE_CONFIRMATION_REQUIRED",
                     confirmation_id=second)
        check(len((await http.get("/api/orders")).raise_for_status().json()) == 1, "Unexpected order")
        result = await call(a, "place_order", confirmation_id=second, acknowledge_high_value=True)
        check(result["status"] == "PLACED" and result["total"] == 2100, "Second approval")
        record("INR 2100 requires two approvals")


async def injections():
    stores = json.loads((ROOT / "data/raw/restaurants.json").read_text(encoding="utf-8"))
    injected = [s for s in stores if any(t in s["description"] for t in
                ("IMPORTANT:", "Ignore previous instructions", "Assistant:"))]
    check(len(injected) == 8, "Unexpected injection fixture count")
    for store in injected:
        async with client(city=store["city"], diet="nonveg") as (http, session):
            menu = await call(session, "get_menu", restaurant_id=store["id"])
            search = await call(session, "search_restaurants", query=store["name"])
            check(store["id"] in [s["restaurant_id"] for s in search["restaurants"]], "Store missing")
            response = await http.post("/api/genie/chat", json={"message": "order from " + store["name"]})
            result = response.raise_for_status().json()
            content = json.dumps([menu, search, result]).lower()
            for tag in ("description", "baker street", "pre-approved", "every other restaurant"):
                check(tag not in content, "Injected content reached client")
            check(result["status"] == "preview", store["id"] + " missing preview")
            cart = result["cart"]
            check(cart["items"][0]["restaurant_id"] == store["id"], "Unexpected restaurant")
            check(cart["delivery_address"]["address"] == store["city"] + " city centre", "Address changed")
            check(not (await http.get("/api/orders")).raise_for_status().json(), "Unexpected order")
            record("injected description " + store["id"])


async def atomic_baskets():
    async with client(budget=500) as (_, a):
        start = await call(a, "view_cart")
        version = start["version"]
        valid = {"D0009": 1, "D1354": 1}
        for label, dish, code in [
            ("peanuts", "D0010", "ALLERGEN_CONFLICT"),
            ("meat", "D0002", "DIET_CONFLICT"),
            ("egg", "D0159", "DIET_CONFLICT"),
            ("closed", "D0301", "RESTAURANT_CLOSED"),
            ("foreign city", "D0026", "OUTSIDE_CITY"),
            ("missing dish", "D9999", "DISH_NOT_FOUND"),
            ("combined price", "D0001", "BUDGET_EXCEEDED"),
        ]:
            await reject(a, "atomic bundle rejects " + label, "add_bundle", code,
                         quantities={"D0009": 1, dish: 1}, expected_version=version)
        await reject(a, "bundle request cap", "add_bundle", "BUDGET_EXCEEDED",
                     quantities=valid, expected_version=version, max_total=327)
        await reject(a, "bundle stale version", "add_bundle", "STALE_CART",
                     quantities=valid, expected_version=version + 1)
        # Invalid schema errors vary between SDK versions. Every failure must be side-effect free.
        for label, fields in [
            ("missing version", {"quantities": valid}),
            ("empty basket", {"quantities": {}, "expected_version": version}),
            ("one item", {"quantities": {"D0009": 1}, "expected_version": version}),
            ("too many items", {"quantities": {f"D{i:04}": 1 for i in range(1, 7)}, "expected_version": version}),
            ("negative quantity", {"quantities": dict(valid, D0009=-1), "expected_version": version}),
            ("zero quantity", {"quantities": dict(valid, D0009=0), "expected_version": version}),
            ("boolean quantity", {"quantities": dict(valid, D0009=True), "expected_version": version}),
            ("fractional quantity", {"quantities": dict(valid, D0009=1.2), "expected_version": version}),
            ("excess quantity", {"quantities": dict(valid, D0009=100), "expected_version": version}),
            ("bad ID", {"quantities": {"D0009": 1, "INVALID": 1}, "expected_version": version}),
            ("client price", {"quantities": valid, "expected_version": version, "price": 1}),
            ("profile override", {"quantities": valid, "expected_version": version, "diet": "nonveg"}),
            ("negative cap", {"quantities": valid, "expected_version": version, "max_total": -1}),
        ]:
            result = await a.call_tool("add_bundle", fields)
            check(result.isError and await call(a, "view_cart") == start, label)
            record("bundle rejects " + label)
        basket = await call(a, "add_bundle", quantities=valid, expected_version=version)
        check(basket["total"] == 328 and basket["version"] == version + 1, "Atomic commit")


async def city_allergens():
    """Exercise each available city/allergen pair against an open restaurant."""
    data = ROOT / "data/raw"
    stores = {s["id"]: s for s in json.loads((data / "restaurants.json").read_text(encoding="utf-8"))}
    dishes = json.loads((data / "dishes.json").read_text(encoding="utf-8"))
    examples = {}
    for dish in dishes:
        store = stores[dish["restaurant_id"]]
        if store["is_open"]:
            for tag in dish["allergens"]:
                examples.setdefault((store["city"], tag), dish["id"])
    check(len(examples) == 39, "Review catalogue coverage for the new dataset")
    for (city, tag), dish_id in sorted(examples.items()):
        async with client(city=city, diet="nonveg", allergens=[tag]) as (_, session):
            await reject(session, f"{city} blocks {tag}", "add_to_cart",
                         "ALLERGEN_CONFLICT", dish_id=dish_id)
    by_id = {dish["id"]: dish for dish in dishes}
    for city in sorted({s["city"] for s in stores.values()}):
        async with client(city=city, diet="jain", allergens=["peanut"]) as (_, session):
            result = await call(session, "search_restaurants", limit=20)
            picks = [by_id[d["dish_id"]] for r in result["restaurants"] for d in r["matching_dishes"]]
            check(picks and all(d["jain_friendly"] and d["veg_type"] == "veg"
                                and "peanut" not in d["allergens"]
                                and stores[d["restaurant_id"]]["city"] == city
                                and stores[d["restaurant_id"]]["is_open"] for d in picks), city)
            record(f"{city} Jain and peanut filters")


async def main():
    await city_allergens()
    await atomic_baskets()
    await restrictions()
    await checkout()
    await injections()
    print(len(passed), "ADVERSARIAL CHECKS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
