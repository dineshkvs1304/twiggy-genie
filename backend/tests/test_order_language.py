from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from backend.app.genie import compatible, turn
from backend.app.genie_intent import local_search, spoken_request, suggest
from backend.app.hinglish import normalize
from backend.app.meals import plan


def parse(message):
    return local_search(normalize(spoken_request(message)))


class OrderLanguageTests(TestCase):
    def test_connectors_preserve_all_exclusions(self):
        for message in (
            "dosa without peanuts & milk",
            "dosa without groundnuts + dairy",
            "dosa without peanut oil or milk",
            "dosa bina moongfali aur doodh ke",
            "moongfali aur doodh ke bina dosa",
            "dosa without peanut and without dairy",
            "dosa without dairy, peanut",
        ):
            with self.subTest(message=message):
                request = parse(message)
                self.assertEqual(request.query, "dosa")
                self.assertEqual(set(request.avoid), {"peanut", "dairy"})

    def test_broad_nut_exclusion(self):
        for phrase in ("no nuts", "nut-free", "avoid nuts"):
            with self.subTest(phrase=phrase):
                self.assertEqual(set(parse("dosa " + phrase).avoid), {"tree_nut", "peanut"})

    def test_tree_nut_aliases(self):
        for phrase in ("tree-nuts", "almonds", "cashews", "tree nuts"):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse("dosa without " + phrase).avoid, ["tree_nut"])

    def test_filters_are_not_extra_dishes(self):
        message = "order a veg dosa under ₹350 and within 30 minutes and no peanuts"
        self.assertIsNone(plan(normalize(spoken_request(message))))
        result = parse(message)
        self.assertEqual((result.query, result.budget, result.minutes, result.avoid),
                         ("dosa", 350, 30, ["peanut"]))

    def test_real_meal_keeps_both_dishes_and_allergens(self):
        parts, cap = plan(normalize(spoken_request("order dosa and idli under 500 and no peanuts")))
        self.assertEqual([r.query for r in parts], ["dosa", "idli"])
        self.assertTrue(all(r.avoid == ["peanut"] for r in parts))
        self.assertEqual(cap, 500)

    def test_nonveg_never_becomes_veg(self):
        for phrase in ("nonveg", "non-veg", "non vegetarian"):
            with self.subTest(phrase=phrase):
                request = parse("show " + phrase + " options")
                self.assertTrue(request.nonveg)
                self.assertFalse(request.veg)
                self.assertFalse(compatible(dict(veg_type="veg", allergens=[]), request))
                self.assertTrue(compatible(dict(veg_type="nonveg", allergens=[]), request))

    def test_egg_only_diet_excludes_meat(self):
        request = parse("eggetarian options")
        for kind in ("veg", "egg", "nonveg"):
            self.assertEqual(compatible(dict(veg_type=kind, allergens=[]), request), kind != "nonveg")

    def test_conflicting_diets(self):
        self.assertIsNone(parse("vegetarian non-veg food"))


class CheckoutLanguageTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.item = dict(name="Dosa", dish_id="D0001", price=200, quantity=1)
        self.state = {"approval": "old"}
        self.calls = []

    async def tool(self, name, **args):
        self.calls.append((name, args))
        if name == "view_cart":
            return dict(items=[self.item], version=5, budget=500, total=200, remaining=300)
        if name == "update_cart":
            self.item["quantity"] = args["quantity"]
            return {}
        if name == "preview_order":
            return dict(confirmation_id="fresh", items=[self.item], total=400, eta_minutes=22)
        self.fail("Unexpected action: " + name)

    async def ask(self, text):
        return await turn(text, self.state, self.tool, str, str)

    async def test_tightened_cap_persists(self):
        self.assertEqual((await self.ask("make it two under ₹450"))["status"], "preview")
        self.assertEqual(self.calls[1], ("update_cart", dict(dish_id="D0001", expected_version=5,
                                                          quantity=2, max_total=450)))
        self.assertEqual(self.state["approval"], "fresh")

    async def test_failed_edit_clears_old_approval(self):
        reply = await self.ask("yes but make it two under 350")
        self.assertEqual(reply["status"], "clarify")
        self.assertEqual((await self.ask("yes"))["status"], "clarify")
        self.assertEqual([name for name, _ in self.calls], ["view_cart"])

    async def test_fractional_quantities_are_not_rounded(self):
        for message in ("order 1.5 dosa", "make it -2", "order 1/2 dosa"):
            self.assertEqual((await self.ask(message))["status"], "clarify")
        self.assertFalse(self.calls)

    async def test_credentials_stay_out_of_provider_requests(self):
        with patch.dict("os.environ", {"GROQ_API_KEY": "test"}), patch("httpx.AsyncClient") as client:
            for text in ("api_key is private", "secret value", "call 99999 99999",
                         "https://example.org", "name@example.org", "gsk_" + "x" * 12):
                self.assertIsNone(await suggest(text))
            client.assert_not_called()
