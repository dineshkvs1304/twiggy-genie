import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from backend.app.genie_intent import read_tool
from backend.app.genie_stream import encode, events


def chunk(name="", args="", index=0, finish=None):
    call = dict(index=index, function=dict(name=name, arguments=args))
    choice = dict(delta=dict(tool_calls=[call]), finish_reason=finish)
    return "data: " + json.dumps({"choices": [choice]}) + "\n\n"


def response(*parts):
    return httpx.Response(200, text="".join(parts))


DONE = "data: [DONE]\n\n"


class StreamingTests(IsolatedAsyncioTestCase):
    async def test_fragmented_call(self):
        data = response(chunk("find_food", '{"qu'), chunk(args='ery":"dosa"}', finish="tool_calls"), DONE)
        self.assertEqual((await read_tool(data)).query, "dosa")

    async def test_truncated_call(self):
        data = response(chunk("find_food", '{"query":"dosa"}', finish="tool_calls"))
        self.assertIsNone(await read_tool(data))

    async def test_unfinished_call(self):
        data = response(chunk("find_food", '{"query":"dosa"}'), DONE)
        self.assertIsNone(await read_tool(data))

    async def test_only_one_search(self):
        data = response(chunk("find_food"), chunk("find_food", index=1, finish="tool_calls"), DONE)
        self.assertIsNone(await read_tool(data))

    async def test_model_cannot_checkout(self):
        data = response(chunk("place_order", '{"query":"dosa"}', finish="tool_calls"), DONE)
        self.assertIsNone(await read_tool(data))

    async def test_untrusted_newline_stays_inside_json(self):
        self.assertEqual(encode("delta", {"text": "₹1\n\nevent: done"}).count("\n"), 3)

    async def test_tool_event_before_result(self):
        release = asyncio.Event()

        async def chat(*args, emit):
            emit("tool_start", {"tool": "view_cart"})
            await release.wait()
            return {"reply": "Total ₹300."}

        with patch("backend.app.genie_stream.genie_api.chat", chat):
            stream = events("cart", "token", "key")
            self.assertIn("event: ready", await anext(stream))
            self.assertIn("event: tool_start", await asyncio.wait_for(anext(stream), 2))
            release.set()
            frames = [frame async for frame in stream]
            self.assertEqual(len(frames), 3)
            self.assertIn("event: done", frames[-1])

    async def test_disconnect_stops_producer(self):
        ended = asyncio.Event()

        async def chat(*args, emit):
            try:
                emit("tool_start", {"tool": "view_cart"})
                await asyncio.Event().wait()
            finally:
                ended.set()

        with patch("backend.app.genie_stream.genie_api.chat", chat):
            stream = events("cart", "token", "key")
            await anext(stream)
            await anext(stream)
            await stream.aclose()
            self.assertTrue(ended.is_set())

    async def test_busy_conversation(self):
        with patch("backend.app.genie_stream.genie_api.chat", side_effect=HTTPException(409, "Busy")):
            frames = [frame async for frame in events("cart", "token", "key")]
            self.assertIn("event: error", frames[-1])
            self.assertIn("409", frames[-1])

    async def test_unexpected_error_is_private(self):
        with patch("backend.app.genie_stream.genie_api.chat", side_effect=RuntimeError("secret")):
            frames = [frame async for frame in events("cart", "token", "key")]
            self.assertIn("event: error", frames[-1])
            self.assertNotIn("secret", "".join(frames))

    async def test_streaming_provider_only_receives_message_and_search_schema(self):
        from backend.app.genie_intent import suggest
        import os
        client = httpx.AsyncClient
        def handler(request):
            body = json.loads(request.content)
            self.assertTrue(body["stream"])
            self.assertEqual([t["function"]["name"] for t in body["tools"]], ["find_food"])
            self.assertEqual(body["messages"][-1]["content"], "breakfast please")
            return response(chunk("find_food", '{"query":"dosa"}', finish="tool_calls"), DONE)
        with patch.dict(os.environ, {"GROQ_API_KEY": "mock"}), patch(
            "backend.app.genie_intent.httpx.AsyncClient",
            side_effect=lambda **kw: client(transport=httpx.MockTransport(handler), **kw)
        ):
            self.assertEqual((await suggest("breakfast please", stream=True)).query, "dosa")
