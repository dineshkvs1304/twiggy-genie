"""Exercise checkout against the local simulated development server."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx


def run():
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False, timeout=20) as client:
        def post(path, **body):
            return client.post(path, json=body).raise_for_status().json()

        token = post("eval/token", city="Bengaluru", diet="veg", allergens=["peanut"], budget=3000)
        client.headers["Authorization"] = "Bearer " + token["token"]
        try:
            post("cart/items", dish_id="D0009", quantity=1)
            preview = post("orders/preview")
            gate = Barrier(4, timeout=10)

            def attempt(_):
                gate.wait()
                return client.post("orders", json={"confirmation_id": preview["confirmation_id"]})

            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(attempt, range(4)))
            if sorted(r.status_code for r in replies) != [201, 409, 409, 409]:
                raise RuntimeError("Expected one created order and three conflicts")
            if client.get("cart").raise_for_status().json()["items"]:
                raise RuntimeError("Cart was not cleared")
            print("PASS | 4 concurrent requests | 1 created | 3 rejected")
            post("cart/items", dish_id="D1354", quantity=21)
            preview = post("orders/preview")
            pending = post("orders", confirmation_id=preview["confirmation_id"])
            if pending["status"] != "HIGH_VALUE_CONFIRMATION_REQUIRED" or "order_id" in pending:
                raise RuntimeError("Additional approval missing")
            receipt = post("orders", confirmation_id=pending["confirmation_id"],
                           acknowledge_high_value=True)
            if receipt["total"] != 2100 or receipt["status"] != "PLACED":
                raise RuntimeError("Incorrect high-value order")
            print("PASS | INR 2100 | Second approval required and completed")
        finally:
            client.post("auth/logout").raise_for_status()


if __name__ == "__main__":
    run()
