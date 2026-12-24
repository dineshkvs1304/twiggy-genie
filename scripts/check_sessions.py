"""Verify profile persistence across new sessions with an isolated synthetic account."""
import os
import secrets
from uuid import uuid4

import httpx


def verify():
    origin = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000")
    credentials = dict(email=f"check-{uuid4().hex}@example.com", password=secrets.token_urlsafe(24))
    profile = dict(city="Bengaluru", diet="veg", budget=500, allergens=["peanut"])
    with httpx.Client(base_url=origin, timeout=90, trust_env=False) as http:
        for action in ("signup", "login"):
            body = {**profile, **credentials} if action == "signup" else credentials
            token = http.post(f"/api/auth/{action}", json=body).raise_for_status().json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            try:
                saved = http.get("/api/profile", headers=headers).raise_for_status().json()
                assert all(saved[k] == v for k, v in profile.items()), "Profile mismatch"
                if action == "signup":
                    profile["budget"] = 640
                    http.put("/api/profile", headers=headers, json=profile).raise_for_status()
            finally:
                http.post("/api/auth/logout", headers=headers).raise_for_status()
            assert http.get("/api/profile", headers=headers).status_code == 401, "Session not revoked"
    print("Signup, saved preferences, login and logout passed")


if __name__ == "__main__":
    verify()
