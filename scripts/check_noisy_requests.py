"""Counterfactual conversations on synthetic guests. No checkout or cart edits."""
from contextlib import contextmanager
import httpx

from evaluate_genie import DISHES, STORES, ORIGIN, eligible


@contextmanager
def guest(city):
    profile = dict(city=city, diet="veg", budget=1000, allergens=["peanut"])
    with httpx.Client(base_url=ORIGIN, timeout=90, trust_env=False) as client:
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token

        def ask(message, status, reason=None):
            result = client.post("/api/genie/chat", json={"message": message}).raise_for_status().json()
            assert result["status"] == status, (city, message, result["status"])
            assert all(step["ok"] and step["tool"] in {"view_cart", "search_restaurants", "explain_availability"}
                       for step in result["trace"]), message
            if reason:
                assert reason in result["availability"]["reasons"], (city, message, reason)
            if status == "suggestion":
                assert result["options"]
                for item in result["options"]:
                    assert eligible(DISHES[item["dish_id"]], profile, {}, result["quantity"])
            return result

        try:
            yield profile, ask
            assert not client.get("/api/cart").raise_for_status().json()["items"]
            assert not client.get("/api/orders").raise_for_status().json()
        finally:
            client.post("/api/auth/logout").raise_for_status()


def check():
    cities = sorted({s["city"] for s in STORES.values()})
    for city in cities:
        with guest(city) as (profile, ask):
            valid = [d for d in DISHES.values() if eligible(d, profile, {}, 1)]
            store = STORES[valid[0]["restaurant_id"]]["name"]
            floor = min(d["price"] for d in valid if STORES[d["restaurant_id"]]["name"] == store)
            typo = store[:1] + store[2:]
            first = ask("order from " + typo, "no_match", "MISSING_RESTAURANT")
            assert first["availability"]["similar_restaurant"] == store, store
            assert ask("yes", "suggestion")["dish"]["restaurant"] == store
            ask("yes", "clarify")
            low = ask(f"order from {store} under {floor-1}", "no_match", "BUDGET_LIMIT")
            assert low["availability"]["minimum_total"] == floor
            late = ask(f"order from {store} in 1 minute", "no_match", "ETA_LIMIT")
            assert late["availability"]["minimum_total"] is None
            ask("order from Imaginary Kitchen 9999", "no_match", "MISSING_RESTAURANT")
            ask("no", "stopped")
            ask("yes", "clarify")
            print(city, "4 recovery scenarios passed", flush=True)

    with guest("Bengaluru") as (profile, ask):
        ask("order from Spice Junction 13", "no_match", "RESTAURANT_CLOSED")
        prices = [d["price"] for d in DISHES.values()
                  if "masala dosa" in d["name"].lower() and eligible(d, profile, {}, 2)]
        cap = 2 * min(prices)
        rejected = ask(f"show me two masala dosas under {cap-1}", "no_match", "BUDGET_LIMIT")
        assert rejected["availability"]["minimum_total"] == cap
        accepted = ask(f"show me two masala dosas under {cap}", "suggestion")
        assert accepted["quantity"] == 2 and accepted["dish"]["price"] * 2 == cap
    print("26 NOISY REQUEST CHECKS PASSED")


if __name__ == "__main__":
    check()
