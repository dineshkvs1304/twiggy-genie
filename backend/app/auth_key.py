import os
from secrets import token_urlsafe

from .database import ROOT

KEY_PATH = ROOT / ".env.jwt"


def signing_key():
    value = os.getenv("TWIGGY_JWT_SECRET")
    if value is None and KEY_PATH.exists():
        value = KEY_PATH.read_text(encoding="ascii").strip()
    if not value or len(value.encode()) < 32:
        raise RuntimeError("Set TWIGGY_JWT_SECRET or run python -m backend.app.auth_key")
    return value


if __name__ == "__main__":
    if not KEY_PATH.exists() and not os.getenv("TWIGGY_JWT_SECRET"):
        with KEY_PATH.open("x", encoding="ascii") as file:
            file.write(token_urlsafe(48))
        KEY_PATH.chmod(0o600)
    signing_key()
    print("JWT signing key ready.")
