"""Race two submissions per guest against the simulator, then check persisted orders."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx


def check(client):
    profile = dict(city="Bengaluru", diet="veg", allergens=[], budget=500)
    guests = []
    barrier = Barrier(4)

    def place(guest):
        headers, approval = guest
        barrier.wait(timeout=15)
        return client.post("orders", headers=headers, json={"confirmation_id": approval})

    try:
        for _ in range(2):
            response = client.post("eval/token", json=profile).raise_for_status()
            headers = {"Authorization": "Bearer " + response.json()["token"]}
            assert response.headers.get("cache-control") == "no-store"
            client.post("cart/items", headers=headers, json={"dish_id": "D0009"}).raise_for_status()
            preview = client.post("orders/preview", headers=headers).raise_for_status().json()
            guests.append((headers, preview["confirmation_id"]))

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(place, guests * 2))
        ids = set()
        for index, (headers, _) in enumerate(guests):
            success, replay = sorted(results[index::2], key=lambda r: r.status_code)
            assert success.status_code == 201 and replay.status_code == 409
            assert replay.json()["error"] == "INVALID_CONFIRMATION"
            order_id = success.json()["order_id"]
            history = client.get("orders", headers=headers).raise_for_status().json()
            assert [row["order_id"] for row in history] == [order_id]
            ids.add(order_id)
            client.post(f"orders/{order_id}/cancel", headers=headers).raise_for_status()
        assert len(ids) == 2
        print("Two isolated guests, four simultaneous submissions, exactly two orders.")
    finally:
        for headers, _ in guests:
            client.post("auth/logout", headers=headers)


if __name__ == "__main__":
    origin = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
    with httpx.Client(base_url=origin + "/api/", timeout=45, trust_env=False) as client:
        check(client)
