"""Session-scoped conversation state and a credential-bound MCP client."""
import asyncio
import base64
import hmac
import os
import time
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import Field
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .cart import Command
from .database import engine
from .genie import CRAVINGS, Rejected, answer, turn
from .recovery import explain
from .models import Conversation
from .sessions import resolve


class Message(Command):
    message: str = Field(min_length=1, max_length=500, pattern=r"\S")


def start(token, key):
    # Release the DB connection before calling back into the commerce service.
    with Session(engine()) as db:
        login = resolve(db, token, key) if token else None
        if not login:
            raise HTTPException(401, "Invalid or expired session")
        sid = login.id
        db.execute(insert(Conversation).values(id=sid, user_id=login.user_id,
                   state={}).on_conflict_do_nothing(index_elements=["id"]))
        row = db.get(Conversation, sid, with_for_update=True)
        if row.user_id != login.user_id or row.state.get("until", 0) > time.time():
            raise HTTPException(409, "Chat is busy. Wait for the current reply.")
        state = dict(row.state)
        lease = uuid4().hex
        # A crashed turn must never leave an old approval usable.
        row.state = {"lease": lease, "until": time.time() + 90, "order": state.get("order")}
        db.commit()
        return sid, lease, state


def finish(sid, lease, state):
    with Session(engine()) as db:
        row = db.get(Conversation, sid, with_for_update=True)
        if row and row.state.get("lease") == lease:
            row.state = state
            db.commit()


async def chat(message, token, key, *, emit=None):
    sid, lease, state = await run_in_threadpool(start, token, key)
    secret = hmac.digest(key.encode(), b"genie-preview/" + sid.bytes, "sha256")
    box = Fernet(base64.urlsafe_b64encode(secret))
    trace = []
    url = os.getenv("TWIGGY_MCP_URL", "http://127.0.0.1:8000/mcp")
    try:
        async with asyncio.timeout(45), httpx.AsyncClient(
            headers={"Authorization": "Bearer " + token}, trust_env=False, timeout=15
        ) as client, streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call(name, **args):
                    if emit:
                        emit("tool_start", {"tool": name})
                    before = time.monotonic()
                    result = await session.call_tool(name, args)
                    trace.append(dict(tool=name, ok=not result.isError,
                                      ms=round(1000 * (time.monotonic() - before))))
                    if emit:
                        emit("tool_end", trace[-1])
                    if result.isError:
                        raise Rejected
                    return result.structuredContent

                try:
                    result = await turn(message, state, call,
                                        lambda s: box.encrypt(s.encode()).decode(),
                                        lambda s: box.decrypt(s.encode(), ttl=300).decode(), emit=emit)
                    retry = state.get("retry")
                    if result.get("can_retry") and retry:
                        target = retry["request"]["query"]
                        if target and target not in CRAVINGS:
                            details = await call("explain_availability", request=retry["request"],
                                                 restaurant=retry.get("restaurant", False))
                            result["availability"] = details
                            retry["similar_restaurant"] = details.get("similar_restaurant")
                            reason = explain(details, target)
                            if reason:
                                result["reply"] = reason + " Your cart is unchanged. Show other dishes with the same limits?"
                except (Rejected, InvalidToken):
                    result = answer("blocked", "That action was blocked. Check your cart, budget and preview.")
    except asyncio.CancelledError:
        state.pop("approval", None)
        state.pop("high", None)
        raise
    except Exception as exc:
        state.clear()
        raise HTTPException(503, "Chat interrupted. Check cart and order history before retrying.") from exc
    finally:
        await run_in_threadpool(finish, sid, lease, state)
    return dict(**result, trace=trace)
