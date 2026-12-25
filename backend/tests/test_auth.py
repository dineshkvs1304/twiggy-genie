import unittest
from uuid import uuid4
from unittest.mock import patch

from backend.app.limits import Window

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.main import app, database, signing_key
from backend.app.models import Cart, CartItem, User
from backend.app.sessions import resolve

PROFILE = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
KEY = "test-only-" * 5


class AuthTests(unittest.TestCase):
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

    def token(self):
        result = self.client.post("/api/eval/token", json=PROFILE)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {"token"})
        return result.json()["token"]

    def headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def test_guest_limit_before_registration(self):
        now = 0
        limit = Window(4, clock=lambda: now, per_account=1)
        with patch("backend.app.limits.guest_requests", limit):
            headers = self.headers(self.token())
            with patch("backend.app.main.register") as register:
                result = self.client.post("/api/eval/token", json=PROFILE,
                                          headers={"X-Forwarded-For": "192.0.2.1"})
                self.assertEqual(result.status_code, 429)
                self.assertEqual(result.headers["Retry-After"], "60")
                self.assertEqual(result.headers["Cache-Control"], "no-store")
                register.assert_not_called()
            self.assertEqual(self.client.get("/api/cart", headers=headers).status_code, 200)
            now = 60
            self.token()

    def test_fresh_accounts(self):
        a, b = self.token(), self.token()
        self.assertNotEqual(resolve(self.db, a, KEY).user_id, resolve(self.db, b, KEY).user_id)
        uid = resolve(self.db, a, KEY).user_id
        self.assertIsNotNone(self.db.get(Cart, uid))

    def test_all_diets(self):
        for diet in ("jain", "eggetarian", "veg", "nonveg"):
            r = self.client.post("/api/eval/token", json=dict(PROFILE, diet=diet))
            self.assertEqual(r.status_code, 200)

    def test_profile_isolation(self):
        a, b = self.headers(self.token()), self.headers(self.token())
        r = self.client.put("/api/profile", headers=a, json=dict(PROFILE, city="Pune"))
        self.assertEqual(r.json()["city"], "Pune")
        self.assertEqual(self.client.get("/api/profile", headers=b).json()["city"], "Bengaluru")

    def test_missing_and_forged_tokens(self):
        for h in ({}, self.headers("invalid"), self.headers(self.token()+"bad")):
            self.assertEqual(self.client.get("/api/profile", headers=h).status_code, 401)

    def test_revocation(self):
        h = self.headers(self.token())
        self.assertEqual(self.client.post("/api/auth/logout", headers=h).status_code, 200)
        self.assertEqual(self.client.get("/api/profile", headers=h).status_code, 401)

    def test_invalid_profiles(self):
        for change in (dict(city="Unknown"), dict(budget=0), dict(lat=12),
                       dict(allergens=["unlisted"]), dict(user_id="forged")):
            r = self.client.post("/api/eval/token", json=dict(PROFILE, **change))
            self.assertEqual(r.status_code, 422)

    def test_password_redaction(self):
        r = self.client.post("/api/auth/signup", json={"password": "secret"})
        self.assertEqual(r.status_code, 422)
        self.assertNotIn("secret", r.text)

    def test_auth_flow(self):
        credentials = dict(email=f"{uuid4().hex}@example.com", password="Valid pass 123")
        body = dict(PROFILE, **credentials)
        r = self.client.post("/api/auth/signup", json=body)
        self.assertEqual(r.status_code, 201)
        uid = resolve(self.db, r.json()["token"], KEY).user_id
        self.assertTrue(self.db.get(User, uid).password_hash.startswith("$argon2id$"))
        self.assertEqual(self.client.post("/api/auth/signup", json=body).status_code, 409)
        self.assertEqual(self.client.post("/api/auth/login", json=credentials).status_code, 200)
        credentials["password"] = "wrong-pass"
        self.assertEqual(self.client.post("/api/auth/login", json=credentials).status_code, 401)

    def test_nonempty_cart_blocks_profile_change(self):
        token = self.token()
        uid = resolve(self.db, token, KEY).user_id
        self.db.add(CartItem(user_id=uid, dish_id="D0001", quantity=1))
        self.db.commit()
        r = self.client.put("/api/profile", headers=self.headers(token), json=PROFILE)
        self.assertEqual(r.status_code, 409)
