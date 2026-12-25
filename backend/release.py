"""Hosted startup. Run --prepare separately once per release on a dedicated database."""
import argparse
import time
import os
import re
from urllib.parse import urlsplit

import uvicorn
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError, ProgrammingError

from .app.auth_key import signing_key
from .app.database import ROOT, engine


def configure():
    if not os.getenv("TWIGGY_PUBLIC_URL") and os.getenv("RENDER_EXTERNAL_URL"):
        os.environ["TWIGGY_PUBLIC_URL"] = os.environ["RENDER_EXTERNAL_URL"]
    for key in ("DATABASE_URL", "TWIGGY_JWT_SECRET", "TWIGGY_PUBLIC_URL"):
        if not os.environ.get(key, "").strip():
            raise RuntimeError(f"Set {key} in the hosting environment")
    signing_key()
    port = int(os.getenv("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid PORT")
    origin = urlsplit(os.environ["TWIGGY_PUBLIC_URL"])
    if (origin.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9.-]+(:[0-9]{1,5})?", origin.netloc)
            or origin.path not in ("", "/") or origin.query or origin.fragment or not origin.hostname):
        raise ValueError("TWIGGY_PUBLIC_URL must be the exact public HTTPS origin")
    os.environ["MCP_ALLOWED_HOSTS"] = origin.netloc
    os.environ["MCP_ALLOWED_ORIGINS"] = "https://" + origin.netloc
    # The internal MCP client carries user credentials. Never route it to a public host.
    os.environ["TWIGGY_MCP_URL"] = f"http://127.0.0.1:{port}/mcp"
    return port


def catalogue_ready(expected_revision):
    # A normal restart needs one round trip. A new database or an older
    # schema still goes through the guarded migration path below.
    with engine().connect() as db:
        try:
            rows = db.execute(text("""
                SELECT version_num, (SELECT count(*) FROM restaurants),
                       (SELECT count(*) FROM dishes)
                FROM alembic_version
                WHERE to_regclass('login_sessions') IS NOT NULL
                  AND to_regclass('group_drafts') IS NOT NULL
            """)).one_or_none()
        except ProgrammingError as error:
            if getattr(error.orig, "sqlstate", None) == "42P01":
                return False
            raise
        return rows is not None and tuple(rows) == (expected_revision, 120, 3000)


def check_assets():
    for name in ("index.html", "voice.js", "store.js", "table.css"):
        if not (ROOT / "frontend" / name).is_file():
            raise RuntimeError(f"Missing frontend file {name}")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args()
    port = configure()
    check_assets()
    config = Config(str(ROOT / "alembic.ini"))
    head = ScriptDirectory.from_config(config).get_current_head()
    if args.prepare or args.bootstrap:
        tables = None
        for attempt in range(3):
            try:
                if args.bootstrap and catalogue_ready(head):
                    break
                tables = set(inspect(engine()).get_table_names())
                break
            except OperationalError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        if tables is None:
            return serve(port)
        if args.bootstrap and tables and not {"restaurants", "dishes", "alembic_version"} <= tables:
            raise RuntimeError("Bootstrap requires a dedicated empty database or Twiggy schema")
        # Avoid a separate Alembic connection on routine wakes of a seeded service.
        current = None
        if args.bootstrap and "alembic_version" in tables:
            with engine().connect() as db:
                current = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if not current or current != head:
            command.upgrade(config, "head")
        empty = False
        if args.bootstrap:
            with engine().connect() as db:
                empty = db.scalar(text("SELECT NOT EXISTS (SELECT 1 FROM restaurants) "
                                       "AND NOT EXISTS (SELECT 1 FROM dishes)"))
        if empty or args.prepare:
            from .app.seed import seed
            seed()
    if not catalogue_ready(head):
        raise RuntimeError("Catalogue or schema incomplete. Run release preparation.")
    if args.prepare:
        return
    serve(port)


def serve(port):
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    main()
