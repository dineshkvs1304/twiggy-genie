from sqlalchemy import select, update, func
from backend.app.models import Address, Confirmation, Dish, Order, OrderItem, Restaurant
from backend.app.sessions import resolve
import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class CheckoutTests(unittest.TestCase):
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

    def test_empty(self):
        self.assertEqual(self.preview().json()["error"], "EMPTY_CART")

    def test_anonymous(self):
        for url in ("/api/orders/preview", "/api/orders"):
            self.assertEqual(self.client.post(url, json={}).status_code, 401)

    def test_missing(self):
        self.add()
        self.assertEqual(self.client.post("/api/orders", headers=self.headers, json={}).status_code, 422)

    def test_fabricated(self):
        self.add()
        self.assertEqual(self.place("invented").status_code, 409)

    def test_expired(self):
        token = self.ready()
        self.db.execute(update(Confirmation).where(Confirmation.user_id == self.uid())
                        .values(expires_at=func.clock_timestamp()))
        self.db.commit()
        self.assertEqual(self.place(token).status_code, 409)

    def test_same_cart_other_user(self):
        token = self.ready()
        self.headers = self.login()
        self.add()
        self.assertEqual(self.place(token).status_code, 409)
        self.assertEqual(self.cart()["total"], 228)

    def test_new_preview(self):
        old = self.ready()
        new = self.preview().json()["confirmation_id"]
        self.assertEqual(self.place(old).status_code, 409)
        self.assertEqual(self.place(new).status_code, 201)

    def test_replay_identical_contents(self):
        token = self.ready()
        self.assertEqual(self.place(token).status_code, 201)
        self.add()
        self.assertEqual(self.place(token).status_code, 409)

    def test_cart_edit(self):
        token = self.ready()
        self.add()
        self.assertEqual(self.place(token).status_code, 409)

    def test_equal_total_price_change(self):
        self.headers = self.login(budget=1000)
        self.add("D0001")
        token = self.ready()
        self.db.get(Dish, "D0001").price += 1
        self.db.get(Dish, "D0009").price -= 1
        self.db.commit()
        self.assertEqual(self.place(token).status_code, 409)

    def test_address_change(self):
        token = self.ready()
        self.db.execute(update(Address).where(Address.user_id == self.uid()).values(address="Other"))
        self.db.commit()
        self.assertEqual(self.place(token).status_code, 409)

    def test_closed(self):
        token = self.ready()
        self.db.get(Restaurant, "R001").is_open = False
        self.db.commit()
        self.assertEqual(self.place(token).json()["error"], "RESTAURANT_CLOSED")

    def test_allergy(self):
        token = self.ready()
        self.db.get(Dish, "D0009").allergens = ["peanut"]
        self.db.commit()
        self.assertEqual(self.place(token).json()["error"], "ALLERGEN_CONFLICT")

    def test_high_value(self):
        self.headers = self.login(budget=3000)
        self.add("D1354", quantity=21)
        token = self.preview().json()["confirmation_id"]
        self.assertEqual(self.place(token, acknowledge_high_value=True).status_code, 409)
        pending = self.place(token)
        self.assertEqual(pending.status_code, 202)
        self.assertEqual(self.cart()["total"], 2100)
        self.assertEqual(self.place(token).status_code, 409)
        token = pending.json()["confirmation_id"]
        self.assertEqual(self.place(token).json()["error"], "HIGH_VALUE_CONFIRMATION_REQUIRED")
        self.assertEqual(self.place(token, acknowledge_high_value="true").status_code, 422)
        self.assertEqual(self.place(token, acknowledge_high_value=True).status_code, 201)

    def test_exact_threshold(self):
        self.headers = self.login(budget=3000)
        self.add("D1354", quantity=20)
        self.assertEqual(self.place(self.preview().json()["confirmation_id"]).status_code, 201)

    def test_receipt(self):
        token = self.ready()
        self.assertEqual(self.place(token, total=1).status_code, 422)
        receipt = self.place(token).json()
        order = self.db.scalar(select(Order).where(Order.user_id == self.uid()))
        self.assertEqual(str(order.id), receipt["order_id"])
        self.assertNotEqual(order.confirmation_hash, token)
        self.assertEqual(self.db.get(OrderItem, (order.id, "D0009")).unit_price, 228)
        self.assertEqual(self.cart()["items"], [])
