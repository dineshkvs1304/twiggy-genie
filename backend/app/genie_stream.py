"""Server-sent events for a single authenticated POST. Never replay writes."""
import asyncio
import json
import re

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import genie_api
from .database import engine
from .sessions import resolve
from sqlalchemy.orm import Session


def authorize(token, key):
    with Session(engine()) as db:
        if not token or not resolve(db, token, key):
            raise HTTPException(401, "Invalid or expired session")


def encode(event, data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


async def events(message, token, key):
    # Each turn has a fixed, short tool sequence. Keep callbacks synchronous so
    # a slow browser never stalls a checkout holding a conversation lease.
    queue = asyncio.Queue()

    def emit(event, data):
        queue.put_nowait((event, data))

    async def run():
        try:
            result = await genie_api.chat(message, token, key, emit=emit)
            # Render verified reply text only. Model arguments are private.
            for fragment in re.findall(r"\S+\s*", result["reply"]):
                emit("delta", {"text": fragment})
            emit("done", result)
        except HTTPException as exc:
            emit("error", {"status": exc.status_code, "message": exc.detail})
        except Exception:
            emit("error", {"status": 503, "message": "Check your cart and orders before retrying."})

    task = asyncio.create_task(run())
    try:
        yield encode("ready", {"version": 1})
        while True:
            try:
                event, data = await asyncio.wait_for(queue.get(), timeout=8)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield encode(event, data)
            if event in {"done", "error"}:
                break
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def stream(message, token, key):
    await run_in_threadpool(authorize, token, key)
    return StreamingResponse(events(message, token, key), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store, no-transform",
                                      "X-Accel-Buffering": "no"})
