"""Local integration check. Creates two simulated orders and watches a full delivery."""
import json
import os
import httpx

BASE = os.getenv("TWIGGY_TEST_PORT", "8000")
STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def run():
    with httpx.Client(base_url=f"http://127.0.0.1:{int(BASE)}/api/", trust_env=False,
                      timeout=55) as client:
        def post(path, **body):
            return client.post(path, json=body).raise_for_status().json()

        def place():
            preview = post("orders/preview")
            order = post("orders", confirmation_id=preview["confirmation_id"])
            return "orders/" + order["order_id"]

        token = post("eval/token", diet="veg", city="Bengaluru", allergens=["peanut"], budget=500)
        client.headers["Authorization"] = "Bearer " + token["token"]
        try:
            post("cart/items", dish_id="D0009")
            first = place()
            post(first + "/cancel", reason="Changed plans")
            receipt = client.get(first).raise_for_status().json()
            check(receipt["cancellation_reason"] == "Changed plans", "Reason missing")
            with client.stream("GET", first + "/events") as stream:
                stream.raise_for_status()
                check(b"CANCELLED" in stream.read(), "Cancellation event missing")
            cart = post(first + "/reorder")
            check(cart["total"] == 228, "Incorrect reorder price")
            print("PASS | Cancellation, receipt and cart restoration")
            second = place()
            seen = []
            with client.stream("GET", second + "/events") as stream:
                stream.raise_for_status()
                for line in stream.iter_lines():
                    if line.startswith("data: "):
                        status = json.loads(line[6:])["status"]
                        print(status, flush=True)
                        seen.append(status)
            check(seen == STAGES, f"Unexpected events {seen}")
            check(client.post(second + "/cancel").status_code == 409, "Late cancellation")
            check(len(client.get("orders").raise_for_status().json()) == 2, "History mismatch")
            print("PASS | Live delivery, history and late cancellation")
        finally:
            client.post("auth/logout").raise_for_status()


if __name__ == "__main__":
    run()
