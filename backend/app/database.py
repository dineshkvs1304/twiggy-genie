from functools import cache
import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


@cache
def engine():
    raw = os.getenv("DATABASE_URL")
    if not raw:
        raw = (ROOT / ".env.db").read_text(encoding="utf-8").strip()
    url = make_url(raw)
    if url.get_backend_name() not in {"postgresql", "postgres"}:
        raise ValueError("PostgreSQL required")
    return create_engine(url.set(drivername="postgresql+psycopg"), pool_pre_ping=True,
                         pool_recycle=240, pool_use_lifo=True, pool_timeout=12,
                         connect_args={"connect_timeout": 10})
