"""Run against a local development server with a disposable evaluation account."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import httpx


def run():
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False, timeout=15) as client:
        profile = dict(diet="veg", city="Bengaluru", allergens=["peanut"], budget=500)
        token = client.post("eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        try:
            gate = Barrier(4, timeout=10)

            def add(_):
                gate.wait()
                return client.post("cart/items", json={"dish_id": "D0009", "quantity": 1})

            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(add, range(4)))
            codes = sorted(r.status_code for r in replies)
            if codes != [200, 200, 409, 409]:
                raise RuntimeError(f"Unexpected response codes {codes}")
            for r in replies:
                if r.status_code == 409 and r.json()["error"] != "BUDGET_EXCEEDED":
                    raise RuntimeError("Unexpected conflict")
            cart = client.get("cart").raise_for_status().json()
            if (cart["version"], cart["item_count"], cart["total"]) != (2, 2, 456):
                raise RuntimeError("Incorrect concurrent cart result")
            print("PASS | 4 concurrent adds | 2 accepted | 2 over budget | INR 456")
            rejected = client.post("cart/items/D0009/replace",
                                   json={"replacement_id": "D0010", "expected_version": 2})
            if rejected.status_code != 409 or rejected.json()["error"] != "ALLERGEN_CONFLICT":
                raise RuntimeError("Unsafe replacement was not rejected correctly")
            if client.get("cart").raise_for_status().json() != cart:
                raise RuntimeError("A failed replacement changed the cart")
            print("PASS | Allergen swap rejected | Cart unchanged")
            client.delete("cart", params={"expected_version": 2}).raise_for_status()
        finally:
            client.post("auth/logout").raise_for_status()


if __name__ == "__main__":
    run()
