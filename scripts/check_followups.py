"""Exercise compound edits on a disposable guest through chat and the commerce API."""
import os

import httpx


def check(client):
    profile = dict(city="Bengaluru", diet="veg", budget=1000, allergens=[])
    token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    client.headers["Authorization"] = "Bearer " + token

    def ask(message, expected):
        result = client.post("/api/genie/chat", json={"message": message}).raise_for_status().json()
        assert result["status"] == expected, (message, expected, result["status"])
        assert "confirmation_id" not in result and "confirmation_id" not in result.get("cart", {})
        assert not client.get("/api/orders").raise_for_status().json()
        return result

    try:
        options = ask("Hey Genie, show me dosa under five hundred rupees", "suggestion")["options"]
        assert len(options) >= 2
        chosen = options[1]
        info = ask("Does the second one contain peanuts?", "suggestion")
        assert info["dish"] == chosen and "peanut" in info["reply"].lower()
        assert ask("Compare these", "suggestion")["dish"] == chosen
        assert ask("What did I choose?", "suggestion")["dish"] == chosen
        mildest = ask("Which one is the mildest?", "suggestion")["dish"]
        assert mildest["spice_level"] == min(d["spice_level"] for d in options)
        assert not client.get("/api/cart").raise_for_status().json()["items"]
        ask("start over", "stopped")
        picks = ask("I'm hungry, get me something filling under ₹400 without peanuts", "suggestion")
        assert all(d["price"] <= 400 and "peanut" not in d["allergens"] for d in picks["options"])
        chosen = ask("cheapest", "suggestion")["dish"]
        ask("show my cart", "cart")
        ask("thanks", "clarify")
        assert "₹400" in ask("what's my budget?", "cart")["reply"]
        assert ask("what did I pick?", "suggestion")["dish"] == chosen
        ask("start over", "stopped")
        limited = ask("order two dosas under 500, actually make it three", "no_match")
        assert "3 portions" in limited["reply"]
        ask("add it", "clarify")
        for tag in ("peanuts", "gluten"):
            ask(f"Hey Geine ,, order vada pav without {tag}", "no_match")
        assert not client.get("/api/cart").raise_for_status().json()["items"]
        ask("order 1.5 dosa", "clarify")
        ask("order dosa without peanuts and sesame", "clarify")
        picks = ask("show me dosa without peanuts & milk and under 450", "suggestion")
        assert all(not set(d["allergens"]).intersection({"dairy", "peanut"}) for d in picks["options"])
        assert not client.get("/api/cart").raise_for_status().json()["items"]
        first = ask("order one masala dosa under 900 and no peanuts", "preview")["cart"]
        assert first["item_count"] == 1 and first["total"] <= 450
        price = first["total"]
        ask(f"yes but make it two under {2 * price - 1}", "clarify")
        ask("yes", "clarify")
        assert client.get("/api/cart").raise_for_status().json() == {
            k: v for k, v in first.items() if k not in {"expires_at", "delivery_address"}
        }
        second = ask(f"make it two under ₹{2 * price}", "preview")["cart"]
        assert second["item_count"] == 2 and second["remaining"] == 0
        refused = client.post("/api/cart/items", json={"dish_id": first["items"][0]["dish_id"]})
        assert refused.status_code == 409 and refused.json()["error"] == "BUDGET_EXCEEDED"
        ask("no", "stopped")
        ask("yes", "clarify")
        print("COMPOUND ORDER CHECKS PASSED")
    finally:
        client.post("/api/auth/logout").raise_for_status()


if __name__ == "__main__":
    origin = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000")
    with httpx.Client(base_url=origin, trust_env=False, timeout=90) as client:
        check(client)
