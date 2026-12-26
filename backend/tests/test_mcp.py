"""Test the HTTP boundary with disposable local sessions."""
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.auth_key import signing_key
from backend.app.database import engine
from backend.app.main import app
from backend.app.models import Address, Cart, CartItem, User
from backend.app.sessions import LoginSession, resolve


class TransportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))
        cls.headers = {"Accept": "application/json, text/event-stream"}
        cls.token = cls.client.post("/api/eval/token", json={
            "diet": "veg", "city": "Bengaluru", "budget": 500, "allergens": ["peanut"]
        }).raise_for_status().json()["token"]
        with Session(engine()) as db:
            cls.uid = resolve(db, cls.token, signing_key()).user_id
        cls.addClassCleanup(cls.clean)

    @classmethod
    def clean(cls):
        with Session(engine()) as db:
            for model in (LoginSession, CartItem, Cart, Address):
                db.execute(delete(model).where(model.user_id == cls.uid))
            db.execute(delete(User).where(User.id == cls.uid))
            db.commit()

    def rpc(self, method="tools/list", token=None, **params):
        headers = dict(self.headers)
        if token:
            headers["Authorization"] = "Bearer " + token
        return self.client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
        })

    def call(self, name, **args):
        return self.rpc("tools/call", self.token, name=name, arguments=args).raise_for_status().json()["result"]

    def test_unsigned(self):
        self.assertEqual(self.rpc().status_code, 401)

    def test_bad_token(self):
        self.assertEqual(self.rpc(token="bad").status_code, 401)

    def test_logout(self):
        body = dict(email=f"{uuid4().hex}@example.com", password=uuid4().hex, city="Pune", diet="veg")
        token = self.client.post("/api/auth/signup", json=body).raise_for_status().json()["token"]
        with Session(engine()) as db:
            uid = resolve(db, token, signing_key()).user_id
        try:
            self.client.post("/api/auth/logout", headers={"Authorization":"Bearer "+token}).raise_for_status()
            self.assertEqual(self.rpc(token=token).status_code, 401)
        finally:
            with Session(engine()) as db:
                for model in (LoginSession, Cart, Address):
                    db.execute(delete(model).where(model.user_id == uid))
                db.execute(delete(User).where(User.id == uid))
                db.commit()

    def test_discovery(self):
        tools = self.rpc(token=self.token).json()["result"]["tools"]
        self.assertEqual(len(tools), 16)
        self.assertIn("explain_availability", {t["name"] for t in tools})
        self.assertIn("keep_cart_item", {t["name"] for t in tools})
        self.assertIn("get_recommendations", {t["name"] for t in tools})
        self.assertTrue(all(t["outputSchema"]["type"] == "object" for t in tools))

    def test_forged_params(self):
        for k in ("user_id", "price", "ignore_allergens", "approved"):
            self.assertTrue(self.call("add_to_cart", dish_id="D0009", **{k: 1})["isError"])
        self.assertEqual(self.call("view_cart")["structuredContent"]["items"], [])

    def test_bad_quantity(self):
        for v in (0, -1, True, 100, "2"):
            self.assertTrue(self.call("add_to_cart", dish_id="D0009", quantity=v)["isError"])

    def test_missing_confirmation(self):
        self.assertTrue(self.call("place_order")["isError"])

    def test_untrusted_descriptions(self):
        for rid in ("R007","R023","R041","R058","R077","R096","R111","R118"):
            menu = self.call("get_menu", restaurant_id=rid)["structuredContent"]
            self.assertNotIn("description", menu["restaurant"])
            self.assertEqual(len(menu["dishes"]), 25)

    def test_closed_restaurant(self):
        result = self.call("add_to_cart", dish_id="D0301")
        self.assertIn("RESTAURANT_CLOSED", str(result["content"]))

    def test_over_budget(self):
        result = self.call("add_to_cart", dish_id="D0009", quantity=3)
        self.assertIn("BUDGET_EXCEEDED", str(result["content"]))
