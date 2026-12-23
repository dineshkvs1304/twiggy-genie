from datetime import timedelta
from unittest import TestCase
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database
from backend.app.models import GroupDraft


class GroupTests(TestCase):
    def setUp(self):
        conn = engine().connect()
        self.addCleanup(conn.close)
        self.addCleanup(conn.begin().rollback)

        def session():
            with Session(conn, join_transaction_mode="create_savepoint") as db:
                yield db

        app.dependency_overrides[database] = session
        self.addCleanup(app.dependency_overrides.pop, database)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.conn = conn
        self.host = self.user()
        self.guest = self.user(allergens=["peanut"])
        data = self.client.post("/api/groups", headers=self.host).raise_for_status().json()
        self.id = data["id"]
        self.path = "/api/groups/" + self.id
        self.invite = data["invite"]
        self.version = self.join(self.guest).raise_for_status().json()["version"]

    def user(self, **options):
        profile = dict(city="Bengaluru", diet="veg", budget=3000)
        response = self.client.post("/api/eval/token", json={**profile, **options}).raise_for_status()
        return {"Authorization": "Bearer " + response.json()["token"]}

    def join(self, headers):
        return self.client.post("/api/groups/join", headers=headers, json={"invite": self.invite})

    def edit(self, headers, quantity=1, dish="D0009", **extra):
        response = self.client.put(self.path + "/items", headers=headers,
                                   json=dict(version=self.version, dish_id=dish, quantity=quantity, **extra))
        if response.is_success:
            self.version = response.json()["version"]
        return response

    def preview(self):
        return self.client.post(self.path + "/preview", headers=self.host,
                                json={"version": self.version}).raise_for_status().json()["confirmation_id"]

    def place(self, token, ack=False, headers=None):
        return self.client.post(self.path + "/orders", headers=headers or self.host,
                                json=dict(version=self.version, confirmation_id=token,
                                          acknowledge_high_value=ack))

    def test_idempotent_join_private_data(self):
        data = self.join(self.guest).json()
        self.assertEqual((len(data["people"]), data["version"]), (2, self.version))
        for word in ("user_id", "invite", "email", "delivery_address", "host_id"):
            self.assertNotIn(word, str(data))

    def test_nonmember_and_city(self):
        stranger = self.user(city="Pune")
        self.assertEqual(self.join(stranger).status_code, 409)
        self.assertEqual(self.client.get(self.path, headers=stranger).status_code, 404)

    def test_expiry(self):
        with Session(self.conn, join_transaction_mode="create_savepoint") as db:
            row = db.get(GroupDraft, UUID(self.id))
            row.expires_at -= timedelta(hours=3)
            db.commit()
        self.assertEqual(self.join(self.guest).status_code, 410)
        self.assertEqual(self.edit(self.host).status_code, 410)

    def test_own_portions(self):
        self.edit(self.host, 2).raise_for_status()
        self.assertEqual(self.edit(self.guest, 0).status_code, 404)
        self.assertEqual(self.edit(self.guest, member="Host").status_code, 422)
        data = self.edit(self.guest).json()
        self.assertEqual([m["subtotal"] for m in data["people"]], [456, 228])
        self.assertEqual(data["total"], 684)

    def test_guest_allergy(self):
        self.assertEqual(self.edit(self.guest, dish="D0010").status_code, 409)
        self.assertEqual(self.client.get(self.path, headers=self.host).json()["total"], 0)

    def test_changed_guest_budget(self):
        self.edit(self.guest).raise_for_status()
        token = self.preview()
        profile = dict(city="Bengaluru", diet="veg", budget=3000, allergens=["peanut"], address="Home")
        self.client.put("/api/profile", headers=self.guest, json={**profile, "budget": 100}).raise_for_status()
        self.assertEqual(self.place(token).status_code, 409)

    def test_host_budget(self):
        self.assertEqual(self.edit(self.host, 14).status_code, 409)

    def test_guest_cannot_checkout(self):
        self.edit(self.guest).raise_for_status()
        response = self.client.post(self.path + "/preview", headers=self.guest, json={"version": self.version})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.place(self.preview(), headers=self.guest).status_code, 403)

    def test_stale_writes(self):
        stale = self.version
        self.edit(self.host).raise_for_status()
        response = self.client.put(self.path + "/items", headers=self.guest,
                                   json=dict(version=stale, dish_id="D0009", quantity=1))
        self.assertEqual(response.json()["error"], "STALE_GROUP")
        token = self.preview()
        self.edit(self.guest).raise_for_status()
        self.assertEqual(self.place(token).status_code, 409)

    def test_separate_checkout(self):
        self.client.post("/api/cart/items", headers=self.host, json={"dish_id": "D0009"}).raise_for_status()
        self.edit(self.guest).raise_for_status()
        token = self.preview()
        self.assertEqual(self.client.post("/api/orders", headers=self.host,
                                         json={"confirmation_id": token}).status_code, 409)
        self.assertEqual(self.place(token).status_code, 201)
        self.assertEqual(self.place(token).status_code, 409)
        self.assertEqual(self.client.get("/api/cart", headers=self.host).json()["total"], 228)
        self.assertEqual(self.client.get("/api/orders", headers=self.guest).json(), [])

    def test_double_approval(self):
        self.edit(self.guest, 10).raise_for_status()
        first = self.preview()
        self.assertEqual(self.place(first, True).status_code, 409)
        response = self.place(first)
        self.assertEqual(response.status_code, 202)
        second = response.json()["confirmation_id"]
        self.assertEqual(self.place(first).status_code, 409)
        self.assertEqual(self.place(second, True).status_code, 201)
