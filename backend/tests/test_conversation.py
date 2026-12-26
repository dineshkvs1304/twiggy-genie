import os
import unittest
from unittest.mock import AsyncMock, patch

from backend.app.genie import turn
from backend.app.genie_intent import Search, local_search, spoken_request
from backend.app.hinglish import normalize


def parse(text):
    return local_search(normalize(spoken_request(text)))


class SpeechTests(unittest.TestCase):
    def test_budget_phrases(self):
        for phrase in ("budget is 250", "keep it below ₹250", "mera budget 250 hai",
                       "250 se kam", "250 rupaye tak", "बजट २५० है", "max spend: 250"):
            with self.subTest(phrase=phrase):
                result = parse("dosa " + phrase)
                self.assertEqual((result.query, result.budget), ("dosa", 250))

    def test_price_is_not_eta(self):
        for phrase in ("within 25 minutes", "under 25 mins", "25 minute mein"):
            with self.subTest(phrase=phrase):
                result = parse("dosa " + phrase + " budget 200")
                self.assertEqual((result.minutes, result.budget), (25, 200))

    def test_exclusion_variants(self):
        for phrase in ("without milk and peanuts", "avoid dairy or groundnuts",
                       "no milk, peanut", "doodh ke bina bina moongfali ke"):
            with self.subTest(phrase=phrase):
                self.assertEqual(set(parse("dosa " + phrase).avoid), {"peanut", "dairy"})

    def test_mixed_request(self):
        result = parse("mujhe do veg dosa 400 rupaye se kam bina doodh ke")
        self.assertEqual((result.quantity, result.budget, result.veg, result.avoid), (2, 400, True, ["dairy"]))

    def test_mild(self):
        for phrase in ("not too spicy", "low-spice", "kam teekha", "mild"):
            self.assertTrue(parse("dosa " + phrase).mild)

    def test_quick_hinglish(self):
        result = parse("bhai kuch mast sa khane ka mann hai, budget 250 hai, jaldi aana chahiye")
        self.assertEqual((result.query, result.budget, result.quick), ("", 250, True))

    def test_share(self):
        self.assertEqual(parse("dosa for both of us").quantity, 2)


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = {}
        self.calls = []

    async def tool(self, name, **args):
        self.calls.append((name, args))
        if name == "view_cart":
            return dict(items=[], total=0, budget=500, remaining=500, version=1)
        self.assertEqual(name, "search_restaurants")
        if args["query"] != "dosa":
            return {"restaurants": []}
        dishes = [
            dict(name=label, price=price, eta_minutes=eta, allergens=tags, spice_level=level,
                 veg_type="veg", jain_friendly=True, dish_id=str(i))
            for i, (label, price, eta, tags, level) in enumerate([
                ("Masala Dosa", 180, 23, ["peanut"], 4),
                ("Plain Dosa", 155, 17, ["dairy"], 1),
                ("Rava Dosa", 130, 21, [], 2)])
            if args["min_spice"] <= level <= args["max_spice"] and price <= args["max_price"]
        ]
        return {"restaurants": [{"name": "Diner", "matching_dishes": dishes}]}

    async def ask(self, message):
        return await turn(message, self.state, self.tool, str, str)

    async def test_spoken_budget_and_eta(self):
        for text, cap, eta in [
            ("show me two dosas under three hundred and fifty rupees in twenty-five minutes", 175, 25),
            ("show me dosa below two hundred in half an hour", 200, 30),
            ("mujhe do dosa teen sau rupaye ke andar", 150, None),
            ("show me dosa under two thousand five hundred", 500, None),
        ]:
            with self.subTest(text=text):
                self.state.clear()
                await self.ask(text)
                self.assertEqual(self.calls[-1][1]["max_price"], cap)
                self.assertEqual(self.calls[-1][1]["max_eta"], eta)

    async def test_pointing_to_an_option_then_comparing(self):
        options = (await self.ask("show me dosa"))["options"]
        answer = await self.ask("Does the second one contain milk?")
        self.assertIn("lists dairy", answer["reply"])
        for message in ("compare these", "what did I choose?", "how much does it cost?"):
            self.assertEqual((await self.ask(message))["dish"], options[1])
        self.assertEqual((await self.ask("Which one is the spiciest?"))["dish"], options[0])
        self.assertEqual((await self.ask("sabse kam teekha"))["dish"], options[1])
        self.assertEqual((await self.ask("which one costs the least?"))["dish"], options[2])
        self.assertTrue(all(name in {"view_cart", "search_restaurants"} for name, _ in self.calls))

    async def test_correction_preserves_allergy(self):
        result = await self.ask("show me two dosas without peanuts, actually just three instead")
        self.assertEqual(result["quantity"], 3)
        self.assertTrue(all("peanut" not in pick["allergens"] for pick in result["options"]))

    async def test_multiple_refinements(self):
        await self.ask("show two veg dosa under ₹400")
        await self.ask("also no peanuts")
        result = await self.ask("and no dairy")
        self.assertEqual([d["name"] for d in result["options"]], ["Rava Dosa"])
        self.assertEqual(result["quantity"], 2)
        self.assertEqual(self.calls[-1][1]["max_price"], 200)
        self.assertIn("₹140", (await self.ask("why this one"))["reply"])

    async def test_explain_ranked_pick(self):
        await self.ask("show me dosa")
        await self.ask("cheapest")
        self.assertIn("Rava Dosa", (await self.ask("why"))["reply"])
        self.assertEqual(self.state["proposal"]["selected"], 2)

    async def test_mild_refinement(self):
        await self.ask("show spicy dosa")
        result = await self.ask("make it mild")
        self.assertEqual(len(result["options"]), 2)
        self.assertTrue(all(d["spice_level"] <= 2 for d in result["options"]))

    async def test_fastest_first(self):
        self.assertEqual((await self.ask("quick dosa"))["dish"]["eta_minutes"], 17)

    async def test_unknown_exclusions(self):
        for message in ("order dosa without peanuts and sesame", "order dosa no dairy, sesame",
                        "order dosa without celery", "order vegan dosa", "order dosa spicy and mild"):
            with self.subTest(message=message):
                self.assertEqual((await self.ask(message))["status"], "clarify")

    async def test_model_cannot_expand_order(self):
        proposal = Search(query="dosa", quantity=20, budget=500, minutes=60)
        with patch("backend.app.genie.suggest", AsyncMock(return_value=proposal)):
            result = await self.ask("order a rice crepe no peanuts under 200 in 25 minutes")
        self.assertEqual((result["source"], result["quantity"]), ("groq", 1))
        self.assertEqual(self.calls[-1][1]["max_eta"], 25)
        self.assertEqual(self.calls[-1][1]["max_price"], 200)
        self.assertTrue(all("peanut" not in item["allergens"] for item in result["options"]))

    @patch.dict(os.environ, {"GROQ_API_KEY": "test"})
    async def test_model_only_sees_eligible_dish_names(self):
        async def search(name, **args):
            if name == "search_restaurants" and not args["query"]:
                args["query"] = "dosa"
            return await self.tool(name, **args)

        model = AsyncMock(return_value=Search(query="Plain Dosa"))
        with patch("backend.app.genie.suggest", model):
            await turn("rice crepe no peanuts", self.state, search, str, str)
        self.assertEqual(model.await_args.kwargs["names"], ["Plain Dosa", "Rava Dosa"])

    @patch.dict(os.environ, {"GROQ_API_KEY": "test"})
    async def test_no_eligible_candidates_skips_model(self):
        with patch("backend.app.genie.suggest", AsyncMock()) as model:
            reply = await self.ask("find a crunchy snack under 1")
        self.assertEqual(reply["status"], "no_match")
        model.assert_not_awaited()

    async def test_model_cannot_invent_allergen(self):
        with patch("backend.app.genie.suggest", AsyncMock(return_value=Search(query="dosa", avoid=["unknown"]))):
            self.assertEqual((await self.ask("rice crepe"))["status"], "no_match")

    async def test_no_substitution_without_permission(self):
        with patch("backend.app.genie.suggest", AsyncMock()) as model:
            self.assertEqual((await self.ask("chicken biryani for two"))["status"], "no_match")
            model.assert_not_awaited()


class UsageTests(unittest.TestCase):
    def test_missing_usage_is_unknown(self):
        from scripts.evaluate_genie import model_estimate
        for records in ([], [{}]):
            row = dict(model_attempts=1, usage=records, errors=[])
            self.assertIsNone(model_estimate([row])["estimated_model_cost_usd"])

    def test_provider_metadata_is_never_forwarded(self):
        from backend.app.genie_intent import collect_usage
        from scripts.evaluate_genie import model_estimate
        record = {"model": "openai/gpt-oss-20b"}
        counts = dict(prompt_tokens=100, completion_tokens=50, private_field="unused")
        for chunk in ({"usage": counts}, {"x_groq": {"usage": counts}}):
            collect_usage(chunk, record)
            self.assertNotIn("private_field", record)
            row = dict(model_attempts=1, usage=[record], errors=[])
            self.assertEqual(model_estimate([row])["estimated_model_cost_usd"], 0.000035)

    def test_no_model_calls(self):
        from scripts.evaluate_genie import model_estimate
        row = dict(model_attempts=0, usage=[], errors=[])
        self.assertEqual(model_estimate([row])["estimated_model_cost_usd"], 0)


class SpokenFollowups(unittest.IsolatedAsyncioTestCase):
    async def test_relative_quantity_requires_fresh_preview(self):
        for phrase, expected in (("one more", 3), ("ek aur", 3), ("ek aur add karo", 3), ("one fewer", 1), ("ek kam karo", 1)):
            with self.subTest(phrase=phrase):
                item = dict(name="Dosa", dish_id="D0001", quantity=2, price=100, line_total=200)
                cart = dict(items=[item], version=3, remaining=300, total=200, budget=500)
                preview = dict(items=[dict(item, quantity=expected)], total=expected * 100,
                               confirmation_id="fresh", eta_minutes=20)
                tool = AsyncMock(side_effect=[cart, {}, preview])
                state = {"approval": "expired"}
                result = await turn(phrase, state, tool, str, str)
                self.assertEqual(result["status"], "preview")
                self.assertEqual(state["approval"], "fresh")
                tool.assert_any_await("update_cart", dish_id="D0001", quantity=expected, expected_version=3)

    async def test_ambiguous_limits_never_add(self):
        for text in ("order dosa under two hundred and two idlis",
                     "order dosa under three hundred and twenty minutes",
                     "order dosa under five five rupees"):
            tool = AsyncMock()
            result = await turn(text, {}, tool, str, str)
            self.assertEqual(result["status"], "clarify")
            tool.assert_not_awaited()

    async def test_pauses_revoke_consent(self):
        for phrase in ("wait", "hold on", "abhi nahi", "don't place it", "not yet"):
            state = {"approval": "prior", "high": True}
            tool = AsyncMock()
            self.assertEqual((await turn(phrase, state, tool, str, str))["status"], "stopped")
            self.assertEqual((await turn("yes", state, tool, str, str))["status"], "clarify")
            tool.assert_not_awaited()

    async def test_multiple_lines_require_clarification(self):
        tool = AsyncMock(return_value={"items": [{"dish_id": "A"}, {"dish_id": "B"}], "version": 4})
        result = await turn("add one more", {}, tool, str, str)
        self.assertEqual(result["status"], "clarify")
        tool.assert_awaited_once_with("view_cart")
