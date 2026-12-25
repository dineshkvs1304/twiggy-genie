"""Exercise real chat, cart and order endpoints with fresh local profiles."""
from contextlib import contextmanager

import os

import httpx


@contextmanager
def guest(budget=1000, allergens=None):
    with httpx.Client(base_url=os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000"), timeout=60, trust_env=False) as client:
        profile = dict(city="Bengaluru", diet="veg", allergens=allergens or [], budget=budget)
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token

        def ask(message, status):
            data = client.post("/api/genie/chat", json={"message": message}).raise_for_status().json()
            print(message, "->", data["status"], data["reply"], flush=True)
            if status != data["status"]:
                raise ValueError("Expected " + status)
            if client.get("/api/orders").raise_for_status().json():
                raise ValueError("Order placed before approval")
            return data
        try:
            yield ask, client
        finally:
            client.post("/api/auth/logout")


def check():
    with guest() as (ask, client):
        data = ask("Can you get me two masala dosas for less than 500 rupees?", "no_match")
        assert "₹544" in data["reply"] and "₹500" in data["reply"]
        assert not client.get("/api/cart").json()["items"]
        data = ask("Could you get me two masala dosas under ₹600?", "preview")
        assert data["cart"]["items"][0]["quantity"] == 2
        ask("yes but change it to one", "preview")
        assert client.get("/api/cart").json()["item_count"] == 1
    with guest() as (ask, client):
        ask("order fruit custard", "preview")
        ask("add masala dosa", "preview")
        ask("make it two", "clarify")
        cart = ask("fruit custard", "preview")["cart"]
        assert cart["item_count"] == 3
        assert next(i for i in cart["items"] if "Custard" in i["name"])["quantity"] == 2
        ask("remove it", "clarify")
        assert ask("dosa", "preview")["cart"]["item_count"] == 2
    with guest() as (ask, client):
        ask("build a meal under 400", "meal")
        assert not client.get("/api/cart").json()["items"]
        cart = ask("add both", "preview")["cart"]
        assert cart["item_count"] == 2 and cart["total"] <= 400
        ask("no", "stopped")
        ask("yes", "clarify")
    with guest() as (ask, client):
        ask("order 2 fruit custards and 1 masala dosa under 600", "meal")
        cart = ask("add all", "preview")["cart"]
        assert cart["item_count"] == 3 and cart["total"] <= 600
        ask("add all", "clarify")
    with guest(allergens=["dairy"]) as (ask, client):
        ask("order fruit custard and masala dosa", "no_match")
        assert not client.get("/api/cart").json()["items"]
    with guest() as (ask, client):
        data = ask("show me dosa", "suggestion")
        ask("compare them", "suggestion")
        ask("fastest", "suggestion")
        best = min(d["price"] for d in data["options"])
        assert ask("add the cheapest", "preview")["cart"]["total"] == best
    with guest() as (ask, client):
        ask("build a meal under 400", "meal")
        client.post("/api/cart/items", json={"dish_id": "D0009"}).raise_for_status()
        ask("add all", "clarify")
        assert client.get("/api/cart").json()["item_count"] == 1
    with guest(budget=1200) as (ask, client):
        ask("plan a veg dinner for four under 1200 without peanuts within 40 minutes", "meal")
        ask("cheapest", "meal")
        assert not client.get("/api/cart").json()["items"]
        cart = ask("add all", "preview")["cart"]
        assert cart["item_count"] == 4 and cart["total"] <= 1200
        assert all("peanut" not in d["allergens"] and d["eta_minutes"] <= 40 for d in cart["items"])
    with guest() as (ask, client):
        ask("show me dosa under 900 without peanuts", "suggestion")
        ask("which one is fastest?", "suggestion")
        ask("what about its rating?", "suggestion")
        ask("does it contain peanuts?", "suggestion")
        ask("add it", "preview")
        ask("add fruit custard", "preview")
        ask("make the custard two", "preview")
        cart = ask("remove the dosa", "preview")["cart"]
        assert cart["item_count"] == 2 and len(cart["items"]) == 1
        ask("add dosa", "preview")
        cart = ask("actually forget everything except the custard", "preview")["cart"]
        assert cart["item_count"] == 2 and "Custard" in cart["items"][0]["name"]
    print("CONVERSATION CHECKS PASSED")


if __name__ == "__main__":
    check()
