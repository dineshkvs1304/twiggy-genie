import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class CartTests(unittest.TestCase):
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

    def swap(self, target):
        return self.client.post("/api/cart/items/D0009/replace", headers=self.headers,
                                json=dict(replacement_id=target, expected_version=1))

    def test_anonymous(self):
        self.assertEqual(self.client.get("/api/cart").status_code, 401)

    def test_empty(self):
        self.assertEqual(self.cart()["items"], [])
        self.assertFalse(self.cart()["eligible"])

    def test_increment(self):
        self.add()
        self.add()
        self.assertEqual(self.cart()["total"], 456)
        self.assertEqual(self.cart()["item_count"], 2)

    def test_set(self):
        self.add()
        r = self.client.put("/api/cart/items/D0009", headers=self.headers,
                            json=dict(quantity=2, expected_version=1))
        self.assertEqual(r.json()["remaining"], 44)

    def test_stale(self):
        self.add()
        self.assertEqual(self.add(expected_version=0).json()["error"], "STALE_CART")
        self.assertEqual(self.cart()["version"], 1)

    def test_remove(self):
        self.add()
        r = self.client.delete("/api/cart/items/D0009?expected_version=1", headers=self.headers)
        self.assertEqual(r.json()["total"], 0)

    def test_clear(self):
        self.add(max_total=250)
        r = self.client.delete("/api/cart?expected_version=1", headers=self.headers)
        self.assertEqual(r.json()["budget"], 500)

    def test_budget(self):
        self.add()
        self.assertEqual(self.add("D0001").json()["error"], "BUDGET_EXCEEDED")
        self.assertEqual(self.cart()["total"], 228)

    def test_tighter_cap_persists(self):
        self.add(max_total=300)
        self.assertEqual(self.add(max_total=900).status_code, 409)

    def test_exact_cap(self):
        self.assertEqual(self.add(max_total=228).json()["remaining"], 0)

    def test_bad_quantity(self):
        for qty in [True, "2", 0, -1, 100, 1.5]:
            self.assertEqual(self.add(quantity=qty).status_code, 422)

    def test_bad_price(self):
        self.assertEqual(self.add(price=1).status_code, 422)

    def test_user_spoof(self):
        self.assertEqual(self.add(user_id="other").status_code, 422)

    def test_unknown(self):
        self.assertEqual(self.add("D9999").status_code, 404)

    def test_isolation(self):
        self.add()
        self.headers = self.login()
        self.assertEqual(self.cart()["total"], 0)

    def test_diet(self):
        self.assertEqual(self.add("D0002").json()["error"], "DIET_CONFLICT")

    def test_jain(self):
        self.headers = self.login(diet="jain")
        self.assertEqual(self.add("D0001").json()["error"], "DIET_CONFLICT")

    def test_allergy(self):
        self.assertEqual(self.add("D0010").json()["error"], "ALLERGEN_CONFLICT")

    def test_closed(self):
        self.assertEqual(self.add("D0301").json()["error"], "RESTAURANT_CLOSED")

    def test_distance(self):
        self.headers = self.login(city="Pune")
        self.assertEqual(self.add().json()["error"], "OUTSIDE_CITY")

    def test_swap(self):
        self.add()
        self.assertEqual(self.swap("D0001").json()["total"], 343)

    def test_failed_swap(self):
        self.add()
        before = self.cart()
        self.assertEqual(self.swap("D0010").status_code, 409)
        self.assertEqual(self.cart(), before)

    def test_swap_budget(self):
        self.add(quantity=2)
        self.assertEqual(self.swap("D0001").status_code, 409)
        self.assertEqual(self.cart()["total"], 456)

    def test_edit_sets_tighter_limit_for_followup(self):
        self.add()
        result = self.client.put("/api/cart/items/D0009", headers=self.headers,
                                 json=dict(quantity=1, expected_version=1, max_total=400))
        self.assertEqual(result.json()["budget"], 400)
        self.assertEqual(self.add().json()["error"], "BUDGET_EXCEEDED")
        self.assertEqual(self.cart()["item_count"], 1)

    def test_edit_cannot_raise_existing_limit(self):
        self.add(max_total=400)
        before = self.cart()
        result = self.client.put("/api/cart/items/D0009", headers=self.headers,
                                 json=dict(quantity=2, expected_version=1, max_total=500))
        self.assertEqual(result.json()["error"], "BUDGET_EXCEEDED")
        self.assertEqual(self.cart(), before)
