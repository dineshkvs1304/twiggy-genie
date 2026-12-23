import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key
from backend.app.models import Restaurant
from backend.app.discovery import travel_minutes

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class DiscoveryTests(unittest.TestCase):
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

    def search(self, profile=None, status=200, **params):
        token = self.client.post("/api/eval/token", json=profile or PROFILE).json()["token"]
        r = self.client.get("/api/restaurants", params=params,
                            headers={"Authorization": "Bearer " + token})
        self.assertEqual(r.status_code, status, r.text[:200])
        return r.json().get("restaurants", [])

    def test_auth(self):
        self.assertEqual(self.client.get("/api/restaurants").status_code, 401)

    def test_combined(self):
        rows = self.search(max_price=300, min_spice=3, max_eta=30, limit=20)
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["city"], "Bengaluru")
            self.assertTrue(self.db.get(Restaurant, row["restaurant_id"]).is_open)
            self.assertNotIn("description", row)
            for d in row["matching_dishes"]:
                self.assertEqual(d["veg_type"], "veg")
                self.assertNotIn("peanut", d["allergens"])
                self.assertLessEqual(d["price"], 300)
                self.assertLessEqual(d["eta_minutes"], 30)
                self.assertGreaterEqual(d["spice_level"], 3)

    def test_jain(self):
        rows = self.search(dict(PROFILE, diet="jain"))
        self.assertTrue(rows)
        self.assertTrue(all(d["veg_type"] == "veg" and d["jain_friendly"]
                            for r in rows for d in r["matching_dishes"]))

    def test_profile_limit(self):
        self.assertEqual(self.search(dict(PROFILE, budget=91), max_price=9999), [])

    def test_veg_cannot_be_overridden(self):
        self.assertEqual(self.search(veg=False), [])

    def test_spice_zero(self):
        rows = self.search(max_spice=0)
        self.assertTrue(rows)
        self.assertTrue(all(d["spice_level"] == 0 for r in rows for d in r["matching_dishes"]))

    def test_inverted_range(self):
        self.search(min_spice=5, max_spice=1, status=422)

    def test_no_match(self):
        self.assertEqual(self.search(query="unknown restaurant xyz"), [])

    def test_travel_rounding(self):
        self.assertEqual([travel_minutes(x) for x in (0, 4, 4.01)], [0, 10, 11])

    def test_eta_boundary(self):
        rows = self.search(dict(PROFILE, lat=13.04221, lng=77.61355),
                           query="Mysore Masala Dosa", max_distance_km=0, max_eta=10, max_price=343)
        self.assertEqual(rows[0]["restaurant_id"], "R001")
        self.assertIn("D0001", [d["dish_id"] for d in rows[0]["matching_dishes"]])
        self.assertEqual(self.search(max_eta=9), [])

    def test_paging(self):
        self.assertEqual(self.search(limit=4), self.search(limit=2) + self.search(offset=2, limit=2))

    def test_sort(self):
        for option, key in [("rating", "rating"), ("price", "min_price"), ("distance", "distance_km")]:
            values = [r[key] for r in self.search(sort=option)]
            self.assertTrue(values)
            self.assertEqual(values, sorted(values, reverse=option == "rating"))

    def test_cuisine_rating(self):
        rows = self.search(cuisine="south indian", min_rating=4.5)
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["cuisine"], "South Indian")
            self.assertGreaterEqual(row["rating"], 4.5)

    def test_city_override(self):
        self.search(city="Pune", status=422)
