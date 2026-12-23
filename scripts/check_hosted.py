"""Run against your own Twiggy simulator. Creates two guests and one simulated order."""
import argparse
import asyncio
import json
import ssl
import time
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from check_mcp import REQUIRED, call, check


async def events(response):
    response.raise_for_status()
    check("text/event-stream" in response.headers.get("content-type", ""), "Expected SSE")
    event = None
    async for line in response.aiter_lines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            yield event, json.loads(line[5:])


async def verify(url, ca):
    parsed = urlsplit(url)
    check(parsed.hostname and not parsed.username and not parsed.password and
          not parsed.query and not parsed.fragment and parsed.path in ("", "/") and
          (parsed.scheme == "https" or (parsed.scheme == "http" and
           parsed.hostname in {"localhost", "127.0.0.1"})), "Use a trusted HTTPS origin")
    base = url.rstrip("/")
    tls = ssl.create_default_context(cafile=ca)
    async with httpx.AsyncClient(base_url=base, verify=tls, trust_env=False, timeout=65,
                                 follow_redirects=False) as http:
        start = time.monotonic()
        check((await http.get("/health")).raise_for_status().json()["status"] == "ok", "Health")
        print(f"Health responded in {time.monotonic()-start:.2f}s")
        for path, marker in [("/", "Twiggy"), ("/voice.js", "mountVoice"), ("/store.js", "chatPanel")]:
            check(marker in (await http.get(path)).raise_for_status().text, "Missing " + path)
        check((await http.post("/mcp")).status_code == 401, "Anonymous access")
        users = []
        try:
            for _ in range(2):
                profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
                token = (await http.post("/api/eval/token", json=profile)).raise_for_status().json()["token"]
                users.append({"Authorization": "Bearer " + token})
            owner, guest = users
            check(owner != guest, "Fresh users expected")
            http.headers.update(owner)
            async with streamable_http_client(base + "/mcp", http_client=http) as (r, w, _):
                async with ClientSession(r, w) as mcp:
                    await mcp.initialize()
                    tools = (await mcp.list_tools()).tools
                    check(REQUIRED <= {t.name for t in tools} and all(
                        t.inputSchema and t.outputSchema for t in tools), "Missing tool or schema")
                    await call(mcp, "add_to_cart", "ALLERGEN_CONFLICT", dish_id="D0010")
                    await call(mcp, "add_to_cart", "DIET_CONFLICT", dish_id="D0002")
                    await call(mcp, "place_order", "INVALID_CONFIRMATION", confirmation_id="invalid")
                    print(len(tools), "MCP tools discovered. Guardrail checks passed.")
                    async with http.stream("POST", "/api/genie/stream",
                                           json={"message": "order fruit custard"}) as response:
                        trace = []
                        async for name, data in events(response):
                            trace.append(name)
                            if name == "done":
                                check(data["status"] == "preview", "Expected preview")
                        check({"ready", "done", "tool_end", "delta"} <= set(trace), "Incomplete chat")
                    check(not (await http.get("/api/orders")).raise_for_status().json(), "Early order")
                    check((await call(mcp, "view_cart"))["item_count"] == 1, "Cart disagreement")
                    check(not (await http.get("/api/cart", headers=guest)).raise_for_status().json()["items"],
                          "Cart isolation failed")
                    approved = (await http.post("/api/genie/chat", json={"message": "yes"})).raise_for_status().json()
                    check(approved["status"] == "placed" and approved["order"]["simulated"], "Expected simulator")
                    oid = approved["order"]["order_id"]
                    await call(mcp, "track_order", order_id=oid)
                    path = f"/api/orders/{oid}/events"
                    check((await http.get(path, headers=guest)).status_code in (403, 404), "Order isolation")
                    timeline = []
                    async with http.stream("GET", path) as response:
                        async for event, data in events(response):
                            if event == "status":
                                timeline.append((data["status"], time.monotonic()))
                                if len(timeline) == 2:
                                    break
                    check(len(timeline) == 2 and timeline[1][1] - timeline[0][1] > 0.5,
                          "Order events arrived together or were missing. Check proxy buffering.")
                    result = await call(mcp, "cancel_order", order_id=oid)
                    check(result["status"] == "CANCELLED", "Cancellation failed")
                    print("Chat, shared cart, isolation, live events and cancellation passed")
        finally:
            for headers in users:
                await http.post("/api/auth/logout", headers=headers)
        check((await http.post("/mcp", headers=owner)).status_code == 401, "Revoked token accepted")
        print("HOSTED CHECKS PASSED")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin", help="Your Twiggy simulator origin")
    parser.add_argument("--ca", help="Custom CA file for a local HTTPS rehearsal")
    args = parser.parse_args()
    asyncio.run(verify(args.origin, args.ca))
