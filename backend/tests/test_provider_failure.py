"""Exercise the agent against a failing inference transport, without external calls."""
import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from backend.app.genie import turn
from backend.app.limits import Window


class ProviderFailureTests(IsolatedAsyncioTestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "test"})
    async def test_failed_inference_cannot_change_cart(self):
        async def call(tool, **params):
            if tool == "view_cart":
                return dict(items=[], version=1, budget=500, remaining=500, total=0)
            self.assertEqual(tool, "search_restaurants")
            if params["query"]:
                return {"restaurants": []}
            dish = dict(dish_id="sample", eta_minutes=20, name="Masala Dosa", allergens=[], veg_type="veg", price=180)
            return {"restaurants": [{"matching_dishes": [dish]}]}

        for mode in ("timeout", "429", "503", "invalid"):
            for stream in (False, True):
                with self.subTest(mode=mode, stream=stream):
                    requests = []

                    def reply(request):
                        requests.append(request)
                        if mode == "timeout":
                            raise httpx.ReadTimeout("test", request=request)
                        return httpx.Response(200 if mode == "invalid" else int(mode), text="bad data")

                    state = {}
                    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
                    with patch.object(httpx, "AsyncClient", return_value=client), patch(
                        "backend.app.genie_intent.model_requests", Window(1)
                    ):
                        result = await turn(
                            "find a crispy fermented rice crepe from South India under 450 without peanuts",
                            state, call, str, str, emit=(lambda *_: None) if stream else None,
                        )
                    self.assertEqual(len(requests), 1)
                    self.assertEqual(result["status"], "no_match")
                    self.assertNotIn("approval", state)
                    alternative = await turn("yes", state, call, str, str)
                    self.assertEqual(alternative["source"], "alternative")
                    self.assertNotIn("approval", state)
