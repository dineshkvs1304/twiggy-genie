"""Validate provider-backed suggestions and local guardrails on the hosted simulator."""
import asyncio
import os
from urllib.parse import urlsplit

import httpx

from check_hosted import events
from evaluate_genie import model_estimate


async def verify():
    origin = os.environ["TWIGGY_TEST_ORIGIN"]
    assert urlsplit(origin).scheme == "https"
    async with httpx.AsyncClient(base_url=origin, timeout=90, trust_env=False) as client:
        (await client.get("/health")).raise_for_status()
        profile = dict(city="Bengaluru", allergens=["peanut"], diet="veg", budget=500)
        token = (await client.post("/api/eval/token", json=profile)).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token

        async def ask(text):
            response = await client.post("/api/genie/chat", json={"message": text})
            return response.raise_for_status().json()

        async def unchanged():
            assert not (await client.get("/api/cart")).raise_for_status().json()["items"]
            assert not (await client.get("/api/orders")).raise_for_status().json()

        try:
            options = await ask("mujhe veg dosa 450 rupaye se kam dikhao")
            assert options["status"] == "suggestion" and options["source"] == "local"
            choice = await ask("sabse sasta")
            reason = await ask("why this one")
            assert reason["dish"]["dish_id"] == choice["dish"]["dish_id"]
            assert reason["dish"]["name"] in reason["reply"] and "₹" in reason["reply"]
            narrowed = await ask("also no milk")
            assert narrowed["status"] in {"no_match", "suggestion"}
            for item in narrowed.get("options", []):
                assert "dosa" in item["name"].casefold()
                assert not {"dairy", "peanut"}.intersection(item["allergens"])
                assert item["price"] <= 450
            assert (await ask("order dosa without peanuts and sesame"))["status"] == "clarify"
            await unchanged()
            print("Local constraints, explanations and unsupported allergy checks passed")
            message = "find a crispy fermented rice crepe from South India under 450 without peanuts"
            async with client.stream("POST", "/api/genie/stream", json={"message": message}) as response:
                trace = {name: data async for name, data in events(response)}
            await unchanged()
            assert "model_start" in trace, "Provider not invoked"
            assert trace.get("model_end", {}).get("validated"), "No validated provider output"
            result = trace["done"]
            assert result.get("source") == "groq" and result["status"] == "suggestion", result["status"]
            assert "dosa" in result["dish"]["name"].casefold(), "Irrelevant suggestion"
            assert result["options"] and result["quantity"] == 1
            for item in result["options"]:
                assert item["price"] <= 450 and item["veg_type"] == "veg"
                assert "peanut" not in item["allergens"]
            usage = trace["model_end"].get("usage", {})
            estimate = model_estimate([dict(model_attempts=1, usage=[usage], errors=[])])
            print("Separate provider probe", estimate)
            print("MODEL VERIFIED: streaming, read-only, eligible catalogue result", result["dish"]["name"])
        finally:
            await client.post("/api/auth/logout")


if __name__ == "__main__":
    asyncio.run(verify())
