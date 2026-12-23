from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)


def issue(db, user_id, key):
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=24)
    sid = uuid4()
    db.add(LoginSession(id=sid, user_id=user_id, expires_at=expiry))
    token = jwt.encode(dict(sub=str(user_id), jti=str(sid), iat=now, exp=expiry,
                            iss="twiggy", aud="twiggy-commerce"), key, algorithm="HS256")
    db.commit()
    return {"token": token}


def resolve(db, token, key):
    try:
        claims = jwt.decode(token, key, algorithms=["HS256"], issuer="twiggy",
                            audience="twiggy-commerce",
                            options={"require": ["sub", "jti", "exp", "iat"]})
        session = db.get(LoginSession, UUID(claims["jti"]))
        if (session and session.user_id == UUID(claims["sub"])
                and session.expires_at > datetime.now(timezone.utc)):
            return session
    except (jwt.InvalidTokenError, ValueError, TypeError):
        pass
    return None
