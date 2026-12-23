import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class MenuTests(unittest.TestCase):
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


    def fetch(self, path, status=200, **changes):
        token = self.client.post("/api/eval/token", json=dict(PROFILE, **changes)).json()["token"]
        r = self.client.get("/api/" + path, headers={"Authorization": "Bearer " + token})
        self.assertEqual(r.status_code, status, r.text[:200])
        return r.json()

    def test_auth(self):
        for path in ("restaurants/R001", "restaurants/R001/menu", "dishes/D0001",
                     "dishes/D0001/alternatives"):
            self.assertEqual(self.client.get("/api/" + path).status_code, 401)

    def test_menu(self):
        menu = self.fetch("restaurants/R001/menu")
        self.assertEqual(len(menu["dishes"]), 25)
        self.assertEqual(menu["dishes"][0], self.fetch("dishes/D0001"))
        self.assertEqual(menu["eligible_count"], sum(i["eligible"] for i in menu["dishes"]))

    def test_missing(self):
        for path in ("restaurants/R999", "restaurants/R999/menu", "dishes/D9999",
                     "dishes/D9999/alternatives"):
            self.fetch(path, 404)

    def test_closed(self):
        menu = self.fetch("restaurants/R013/menu")
        self.assertEqual(menu["eligible_count"], 0)
        self.assertTrue(all("RESTAURANT_CLOSED" in i["blocked_reasons"]
                            and i["eta_minutes"] is None for i in menu["dishes"]))

    def test_other_city(self):
        item = self.fetch("dishes/D0001", city="Pune")
        self.assertEqual(item["blocked_reasons"], ["OUTSIDE_CITY"])
        self.assertIsNone(item["eta_minutes"])

    def test_profile_allergy(self):
        item = self.fetch("dishes/D0010")
        self.assertFalse(item["eligible"])
        self.assertEqual(item["conflicting_allergens"], ["peanut"])
        self.assertTrue(self.fetch("dishes/D0010", allergens=[])["eligible"])

    def test_combined_blocks(self):
        item = self.fetch("dishes/D0003", allergens=["gluten", "tree_nut"], budget=300)
        self.assertEqual(item["conflicting_allergens"], ["gluten", "tree_nut"])
        self.assertEqual(set(item["blocked_reasons"]), {"ALLERGEN_CONFLICT", "OVER_BUDGET"})

    def test_diet(self):
        self.assertIn("DIET_CONFLICT", self.fetch("dishes/D0002")["blocked_reasons"])

    def test_price_boundary(self):
        self.assertTrue(self.fetch("dishes/D0001", budget=343)["eligible"])
        self.assertFalse(self.fetch("dishes/D0001", budget=342)["eligible"])

    def test_less_spicy(self):
        rows = self.fetch("dishes/D0001/alternatives?less_spicy=true&max_price=300")
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["restaurant_id"], "R001")
            self.assertNotEqual(row["dish_id"], "D0001")
            self.assertLess(row["spice_level"], 4)
            self.assertLessEqual(row["price"], 300)
            self.assertTrue(row["eligible"])
            self.assertNotIn("peanut", row["allergens"])

    def test_no_match(self):
        self.assertEqual(self.fetch("dishes/D0001/alternatives?max_price=1"), [])
        self.assertEqual(self.fetch("dishes/D0013/alternatives?less_spicy=true"), [])

    def test_limit(self):
        self.fetch("dishes/D0001/alternatives?limit=11", 422)

    def test_injected_text_excluded(self):
        for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
            self.assertNotIn("description", self.fetch("restaurants/" + rid))
            self.assertNotIn("description", self.fetch(f"restaurants/{rid}/menu")["restaurant"])

    def test_consistent_with_search(self):
        results = self.fetch("restaurants?limit=20")
        for restaurant in results["restaurants"]:
            menu = self.fetch("restaurants/" + restaurant["restaurant_id"] + "/menu")
            self.assertEqual({i["dish_id"] for i in menu["dishes"] if i["eligible"]},
                             {i["dish_id"] for i in restaurant["matching_dishes"]})
