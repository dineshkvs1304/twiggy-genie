"""Verify that MCP checks database session expiry even with a valid JWT."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.auth_key import signing_key
from backend.app.database import engine
from backend.app.main import app
from backend.app.models import Address, Cart, User
from backend.app.sessions import LoginSession, resolve


class ExpiryTest(TestCase):
    def test_expired_session(self):
        with TestClient(app) as client, Session(engine()) as db:
            token = client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"}).json()["token"]
            session = resolve(db, token, signing_key())
            uid = session.user_id
            try:
                session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
                db.commit()
                result = client.post("/mcp", headers={"Authorization": "Bearer " + token},
                                     json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                self.assertEqual(result.status_code, 401)
            finally:
                db.rollback()
                for model in (LoginSession, Cart, Address):
                    db.execute(delete(model).where(model.user_id == uid))
                db.execute(delete(User).where(User.id == uid))
                db.commit()
