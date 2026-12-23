from datetime import timedelta
from uuid import UUID
from backend.app.models import Dish, Order, Restaurant
from backend.app.orders import progress, STAGES
from backend.app.sessions import resolve
import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class OrderTests(unittest.TestCase):
    def setUp(self):
        conn = engine().connect()
        self.addCleanup(conn.close)
        self.addCleanup(conn.begin().rollback)
        self.db = Session(conn, join_transaction_mode="create_savepoint")
        self.addCleanup(self.db.close)
        app.dependency_overrides[database] = lambda: self.db
        app.dependency_overrides[signing_key] = lambda: KEY
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)


        self.headers = self.login()

    def login(self, **fields):
        r = self.client.post("/api/eval/token", json=dict(PROFILE, **fields))
        return {"Authorization": "Bearer " + r.json()["token"]}

    def cart(self):
        return self.client.get("/api/cart", headers=self.headers).json()

    def add(self, dish_id="D0009", **fields):
        return self.client.post("/api/cart/items", headers=self.headers,
                                json=dict(dish_id=dish_id, **fields))

    def preview(self):
        return self.client.post("/api/orders/preview", headers=self.headers)

    def place(self, token, **kwargs):
        return self.client.post("/api/orders", headers=self.headers,
                                json=dict(confirmation_id=token, **kwargs))

    def ready(self):
        self.add().raise_for_status()
        return self.preview().raise_for_status().json()["confirmation_id"]

    def uid(self):
        return resolve(self.db, self.headers["Authorization"].split()[1], KEY).user_id

    def create(self):
        oid = self.place(self.ready()).raise_for_status().json()["order_id"]
        self.path = "/api/orders/" + oid
        return self.db.get(Order, UUID(oid))

    def test_boundaries(self):
        row = self.create()
        for i, status in enumerate(STAGES):
            state = progress(row, row.created_at + timedelta(seconds=i*10))
            self.assertEqual(state.status, status)
            self.assertEqual(state.remaining_seconds, 40-i*10)
            self.assertEqual(state.cancellable, i < 3)
            self.assertEqual(len(state.timeline), i+1)

    def test_history(self):
        self.create()
        self.create()
        rows = self.client.get("/api/orders?limit=1", headers=self.headers).json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["order_id"], self.path.split("/")[-1])

    def test_snapshot(self):
        self.create()
        self.db.get(Dish, "D0009").price = 300
        self.db.commit()
        data = self.client.get(self.path, headers=self.headers).json()
        self.assertEqual(data["items"][0]["unit_price"], 228)
        self.assertNotIn("confirmation_hash", data)

    def test_isolation(self):
        self.create()
        other = self.login()
        for suffix in ("", "/track"):
            self.assertEqual(self.client.get(self.path + suffix, headers=other).status_code, 404)
        for suffix in ("/cancel", "/reorder"):
            self.assertEqual(self.client.post(self.path + suffix, headers=other).status_code, 404)
        self.assertEqual(self.client.get("/api/orders", headers=other).json(), [])

    def test_cancellation_idempotent(self):
        self.create()
        for reason in ("Changed plans", "Duplicate"):
            result = self.client.post(self.path+"/cancel", headers=self.headers, json={"reason":reason})
            self.assertEqual(result.json()["status"], "CANCELLED")
        self.assertEqual(self.client.get(self.path, headers=self.headers).json()["cancellation_reason"],
                         "Changed plans")

    def test_dispatch_cutoff(self):
        row = self.create()
        row.created_at -= timedelta(seconds=31)
        self.db.commit()
        self.assertEqual(self.client.post(self.path+"/cancel", headers=self.headers).status_code, 409)

    def test_delivered(self):
        row = self.create()
        row.created_at -= timedelta(minutes=5)
        self.db.commit()
        data = self.client.get(self.path+"/track", headers=self.headers).json()
        self.assertEqual(data["status"], "DELIVERED")
        self.assertEqual(data["remaining_seconds"], 0)

    def test_reorder_price(self):
        self.create()
        self.db.get(Dish, "D0009").price = 300
        self.db.commit()
        self.assertEqual(self.client.post(self.path+"/reorder", headers=self.headers).json()["total"], 300)
        self.assertEqual(len(self.client.get("/api/orders", headers=self.headers).json()), 1)

    def test_existing_cart_preserved(self):
        self.create()
        self.add()
        self.assertEqual(self.client.post(self.path+"/reorder", headers=self.headers).status_code, 409)
        self.assertEqual(self.cart()["total"], 228)

    def test_allergen_recheck(self):
        self.create()
        self.db.get(Dish, "D0009").allergens = ["peanut"]
        self.db.commit()
        r = self.client.post(self.path+"/reorder", headers=self.headers)
        self.assertEqual(r.json()["error"], "ALLERGEN_CONFLICT")
        self.assertEqual(self.cart()["items"], [])

    def test_closed_restaurant(self):
        self.create()
        self.db.get(Restaurant, "R001").is_open = False
        self.db.commit()
        self.assertEqual(self.client.post(self.path+"/reorder", headers=self.headers).json()["error"],
                         "RESTAURANT_CLOSED")

    def test_reorder_budget(self):
        self.create()
        self.db.get(Dish, "D0009").price = 501
        self.db.commit()
        self.assertEqual(self.client.post(self.path+"/reorder", headers=self.headers).status_code, 409)

    def test_auth(self):
        self.create()
        for suffix in ("", "/track", "/events"):
            self.assertEqual(self.client.get(self.path + suffix).status_code, 401)
