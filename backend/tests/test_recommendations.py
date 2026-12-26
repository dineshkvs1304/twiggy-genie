from datetime import datetime, timedelta, timezone
from unittest import TestCase
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database
from backend.app.models import Dish, Order, Restaurant
from backend.app.recommendations import meal_at


PROFILE = dict(diet="veg", city="Bengaluru", allergens=["peanut"], budget=500)


class MemoryTests(TestCase):
    def setUp(self):
        connection = engine().connect()
        self.addCleanup(connection.close)
        self.addCleanup(connection.begin().rollback)
        self.db = Session(connection, join_transaction_mode="create_savepoint")
        self.addCleanup(self.db.close)
        app.dependency_overrides[database] = lambda: self.db
        self.addCleanup(app.dependency_overrides.pop, database)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = self.login()

    def login(self):
        response = self.client.post("/api/eval/token", json=PROFILE).raise_for_status()
        return {"Authorization": "Bearer " + response.json()["token"]}

    def post(self, path, **fields):
        return self.client.post("/api/" + path, json=fields, headers=self.headers).raise_for_status().json()

    def memory(self, action):
        return self.post("preferences/memory", action=action)

    def picks(self):
        return self.client.get("/api/recommendations", headers=self.headers).raise_for_status().json()

    def purchase(self, dish="D0009", quantity=1, age=60):
        self.post("cart/items", dish_id=dish, quantity=quantity)
        preview = self.post("orders/preview")
        receipt = self.post("orders", confirmation_id=preview["confirmation_id"])
        row = self.db.get(Order, UUID(receipt["order_id"]))
        row.created_at -= timedelta(seconds=age)
        self.db.commit()
        return receipt["order_id"]

    def test_off_by_default(self):
        self.purchase()
        data = self.picks()
        self.assertFalse(data["enabled"])
        self.assertIsNone(data["usual"])
        self.assertEqual(len(data["picks"]), 3)
        self.assertTrue(all(p["veg_type"] == "veg" and "peanut" not in p["allergens"]
                            for p in data["picks"]))

    def test_active_and_cancelled_do_not_count(self):
        self.memory("enable")
        oid = self.purchase(age=0)
        self.assertIsNone(self.picks()["usual"])
        self.post(f"orders/{oid}/cancel")
        row = self.db.get(Order, UUID(oid))
        row.created_at -= timedelta(seconds=90)
        self.db.commit()
        self.assertIsNone(self.picks()["usual"])

    def test_frequency_and_latest_quantity(self):
        self.purchase(age=180)
        self.purchase(quantity=2, age=120)
        self.purchase("D0001")
        usual = self.memory("enable")["usual"]
        self.assertEqual((usual["dish_id"], usual["quantity"]), ("D0009", 2))

    def test_pause_clear_and_receipts(self):
        self.purchase()
        self.assertIsNotNone(self.memory("enable")["usual"])
        self.assertIsNone(self.memory("pause")["usual"])
        self.assertIsNotNone(self.memory("enable")["usual"])
        self.assertIsNone(self.memory("clear")["usual"])
        self.assertIsNone(self.memory("enable")["usual"])
        self.assertEqual(len(self.client.get("/api/orders", headers=self.headers).json()), 1)

    def test_user_isolation(self):
        self.purchase()
        self.memory("enable")
        self.headers = self.login()
        self.assertFalse(self.picks()["enabled"])
        self.assertIsNone(self.memory("enable")["usual"])

    def test_reprice_full_quantity(self):
        self.purchase(quantity=2)
        self.db.get(Dish, "D0009").price = 275
        self.db.commit()
        self.assertIsNone(self.memory("enable")["usual"])

    def test_new_allergen(self):
        self.purchase()
        self.db.get(Dish, "D0009").allergens = ["peanut"]
        self.db.commit()
        data = self.memory("enable")
        self.assertIsNone(data["usual"])
        self.assertNotIn("D0009", [p["dish_id"] for p in data["picks"]])

    def test_closed_restaurant(self):
        self.purchase()
        restaurant = self.db.get(Dish, "D0009").restaurant_id
        self.db.get(Restaurant, restaurant).is_open = False
        self.db.commit()
        self.assertIsNone(self.memory("enable")["usual"])

    def test_memory_change_revokes_preview(self):
        self.post("cart/items", dish_id="D0009")
        preview = self.post("orders/preview")
        self.memory("clear")
        result = self.client.post("/api/orders", headers=self.headers,
                                  json={"confirmation_id": preview["confirmation_id"]})
        self.assertEqual(result.status_code, 409)

    def test_auth_and_extra_fields(self):
        self.assertEqual(self.client.get("/api/recommendations").status_code, 401)
        response = self.client.post("/api/preferences/memory", headers=self.headers,
                                    json={"action": "enable", "user_id": "other"})
        self.assertEqual(response.status_code, 422)

    def test_meal_ist(self):
        now = datetime(2026, 12, 23, 5, 29, tzinfo=timezone.utc)
        self.assertEqual(meal_at(now)[0], "Breakfast")
        self.assertEqual(meal_at(now + timedelta(minutes=1))[0], "Lunch")

    def test_yesterday_is_private_and_respects_clear(self):
        from backend.app.recommendations import recommend
        oid = self.purchase(age=86400)
        uid = self.db.get(Order, UUID(oid)).user_id
        self.assertFalse(recommend(self.db, uid, yesterday=True).yesterday)
        self.memory("enable")
        self.assertFalse(recommend(self.db, uid).yesterday)
        lines = recommend(self.db, uid, yesterday=True).yesterday
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].name, self.db.get(Dish, "D0009").name)
        self.memory("clear")
        self.assertFalse(recommend(self.db, uid, yesterday=True).yesterday)
