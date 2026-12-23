"""Exercise the real local API and MCP server using disposable evaluation profiles."""
from contextlib import contextmanager

import httpx


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def user(budget=1000):
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60, trust_env=False) as client:
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=budget)
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token

        def send(message, expected):
            response = client.post("/api/genie/chat", json={"message": message})
            check(response.status_code == 200, str(response.status_code))
            result = response.json()
            print(message, "->", result["status"], result["reply"])
            check(result["status"] == expected, f"Expected {expected}")
            check(token not in response.text and "confirmation_id" not in response.text, "Secret leaked")
            return result
        try:
            yield send, client
        finally:
            client.post("/api/auth/logout")


with user() as (send, client), user() as (other, _):
    send("something nice", "clarify")
    send("make it two", "clarify")
    p = send("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian", "preview")
    cart = p["cart"]
    check(cart["total"] <= 300 and cart["eta_minutes"] <= 30, "Budget or ETA")
    check(all(i["veg_type"] == "veg" and "peanut" not in i["allergens"]
              and i["spice_level"] >= 3 for i in cart["items"]), "Food restrictions")
    other("yes", "clarify")
    send("no", "stopped")
    send("yes", "clarify")
    send("preview", "preview")
    client.post("/api/orders/preview").raise_for_status()
    send("yes", "blocked")
    milder = send("swap it for something less spicy", "preview")
    check(milder["cart"]["items"][0]["spice_level"] < cart["items"][0]["spice_level"], "Swap")
    send("yes", "placed")
    send("yes", "clarify")
    send("track my order", "order")
    send("cancel my order", "order")

with user(3000) as (send, _):
    send("fruit custard", "suggestion")
    send("add it", "preview")
    send("make it two", "preview")
    price = send("cart", "cart")["cart"]["items"][0]["price"]
    send(f"make it {3000 // price + 1}", "blocked")
    send(f"make it {2000 // price + 1}", "preview")
    send("haan", "confirm_again")
    send("yes", "placed")
print("GENIE CHECKS PASSED")
