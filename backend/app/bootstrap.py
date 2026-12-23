"""Provision an isolated local PostgreSQL database once."""
from getpass import getpass
import os
import secrets

import psycopg
from psycopg import sql

from .database import ROOT


def provision(port=5432, admin="postgres"):
    target = ROOT / ".env.db"
    if target.exists() or os.getenv("DATABASE_URL"):
        raise SystemExit("Database configuration already exists. Check it before proceeding.")
    password = secrets.token_urlsafe(32)
    with psycopg.connect(host="127.0.0.1", port=port, user=admin, dbname="postgres",
                         password=getpass("Local PostgreSQL administrator password: "),
                         connect_timeout=5, autocommit=True) as db:
        if db.execute("SELECT 1 FROM pg_roles WHERE rolname='twiggy_app'").fetchone() or db.execute(
            "SELECT 1 FROM pg_database WHERE datname='twiggy_genie'"
        ).fetchone():
            raise SystemExit("Existing role or database detected. No changes made.")
        db.execute(sql.SQL("CREATE ROLE twiggy_app LOGIN PASSWORD {}").format(sql.Literal(password)))
        try:
            db.execute("CREATE DATABASE twiggy_genie OWNER twiggy_app")
        except psycopg.Error:
            db.execute("DROP ROLE twiggy_app")
            raise
    with target.open("x", encoding="utf-8") as out:
        out.write(f"postgresql://twiggy_app:{password}@127.0.0.1:{port}/twiggy_genie")
    target.chmod(0o600)
    print("Created twiggy_genie and saved the local connection in .env.db")


if __name__ == "__main__":
    provision()
