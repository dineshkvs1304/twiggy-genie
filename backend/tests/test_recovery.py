from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from backend.app.genie import turn


class RecoveryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = {}
        self.version = 2
        self.calls = []

    async def call(self, name, **args):
        self.calls.append(name)
        if name == "view_cart":
            return dict(items=[], total=0, budget=800, version=self.version, remaining=800)
        self.assertEqual(name, "search_restaurants")
        self.assertEqual(args["max_price"], 300 if self.calls.count(name) == 2 else 150)
        self.assertEqual(args["max_eta"], 30)
        self.assertTrue(args["veg"])
        if args["query"]:
            return {"restaurants": []}
        sample = dict(name="Rice", price=130, veg_type="veg", eta_minutes=25,
                      spice_level=1, jain_friendly=True)
        return {"restaurants": [dict(name="Cafe", matching_dishes=[
            dict(sample, dish_id="D0001", allergens=["peanut"]),
            dict(sample, dish_id="D0002", allergens=[])])]}

    async def ask(self, text):
        with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
            return await turn(text, self.state, self.call, str, str)

    async def missing(self):
        reply = await self.ask("order two veg tacos under 300 in 30 minutes without peanuts")
        self.assertEqual(reply["status"], "no_match")
        self.assertTrue(reply["can_retry"])

    async def test_yes_only_displays_safe_alternatives(self):
        await self.missing()
        result = await self.ask("yes")
        self.assertEqual(result["quantity"], 2)
        self.assertEqual([d["dish_id"] for d in result["options"]], ["D0002"])
        self.assertEqual((await self.ask("yes"))["status"], "clarify")

    async def test_stale(self):
        await self.missing()
        self.version += 1
        self.assertEqual((await self.ask("show alternatives"))["status"], "clarify")
        self.assertEqual(self.calls.count("search_restaurants"), 2)

    async def test_decline(self):
        await self.missing()
        await self.ask("no")
        self.assertEqual((await self.ask("show alternatives"))["status"], "clarify")

    async def test_unrelated_request_expires_offer(self):
        await self.missing()
        await self.ask("cart")
        self.assertEqual((await self.ask("yes"))["status"], "clarify")
