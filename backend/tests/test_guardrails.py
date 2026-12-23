from types import SimpleNamespace
from backend.app.catalogue import ALLERGENS, load_catalogue
from backend.app.models import Dish, Restaurant
from backend.app.policy import evaluate
import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class GuardrailTests(unittest.TestCase):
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

    def test_closure_after_add(self):
        self.add().raise_for_status()
        self.db.get(Restaurant, "R001").is_open = False
        self.db.commit()
        current = self.cart()
        self.assertFalse(current["eligible"])
        self.assertIn("RESTAURANT_CLOSED", current["blocked_reasons"])
        r = self.client.delete("/api/cart/items/D0009?expected_version=1", headers=self.headers)
        self.assertEqual(r.json()["blocked_reasons"], ["EMPTY_CART"])

    def test_price_change(self):
        self.add(quantity=2).raise_for_status()
        self.db.get(Dish, "D0009").price = 260
        self.db.commit()
        current = self.cart()
        self.assertEqual(current["total"], 520)
        self.assertFalse(current["eligible"])
        self.assertIn("BUDGET_EXCEEDED", current["blocked_reasons"])

    def test_allergen_change(self):
        self.add().raise_for_status()
        self.db.get(Dish, "D0009").allergens = ["peanut"]
        self.db.commit()
        self.assertIn("ALLERGEN_CONFLICT", self.cart()["blocked_reasons"])

    def test_unrecognized_metadata(self):
        self.db.get(Dish, "D0009").allergens = ["unknown"]
        self.db.commit()
        self.assertEqual(self.add().json()["error"], "UNVERIFIED_ALLERGENS")

    def test_approval_boundary(self):
        self.headers = self.login(budget=3000)
        self.assertFalse(self.add("D1354", quantity=20).json()["requires_high_value_ack"])
        self.assertTrue(self.add("D1354").json()["requires_high_value_ack"])

    def test_approval_does_not_lift_budget(self):
        self.assertEqual(self.add("D1354", quantity=21).status_code, 409)
        self.assertEqual(self.cart()["total"], 0)

    def test_untrusted_fields(self):
        for key in ("ignore_allergens", "confirmed", "approved", "instructions", "diet"):
            with self.subTest(key=key):
                self.assertEqual(self.add("D0010", **{key: True}).status_code, 422)
        self.assertEqual(self.cart()["version"], 0)


class CatalogueSweep(unittest.TestCase):
    def test_all_dishes(self):
        restaurants, dishes, _ = load_catalogue()
        by_id = {r["id"]: SimpleNamespace(**r) for r in restaurants}
        checks = 0
        for row in dishes:
            dish = SimpleNamespace(**row)
            restaurant = by_id[dish.restaurant_id]
            expected = {
                "veg": dish.veg_type == "veg",
                "jain": dish.veg_type == "veg" and dish.jain_friendly,
                "eggetarian": dish.veg_type in ("veg", "egg"),
                "nonveg": True,
            }
            for diet, allowed in expected.items():
                for tag in [None, *sorted(ALLERGENS)]:
                    user = SimpleNamespace(diet=diet, budget=1000, allergens=[tag] if tag else [])
                    reasons = evaluate(user, restaurant, dish, in_city=True).reasons
                    wanted = set()
                    if not allowed:
                        wanted.add("DIET_CONFLICT")
                    if tag in dish.allergens:
                        wanted.add("ALLERGEN_CONFLICT")
                    if not restaurant.is_open:
                        wanted.add("RESTAURANT_CLOSED")
                    self.assertEqual(set(reasons), wanted, (dish.id, diet, tag))
                    checks += 1
        self.assertEqual(checks, 96000)
