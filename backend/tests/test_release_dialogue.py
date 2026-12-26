from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from backend.app.genie import turn
from backend.app.genie_intent import Search, local_search, menu_choice, spoken_request


class ReleaseDialogueTests(IsolatedAsyncioTestCase):
    def test_menu_label_normalization_is_unambiguous(self):
        names = ["Veg Dum Biryani", "Paneer Biryani"]
        self.assertEqual(menu_choice("  veg DUM   biryani ", names), names[0])
        self.assertIsNone(menu_choice("biryani", names))
        self.assertIsNone(menu_choice("Veg Dum Biryani extra", names))
        self.assertIsNone(menu_choice("rice", ["Rice", "RICE"]))

    def test_colloquial_caps(self):
        for words in ("₹280 tops", "rs 280 max", "my limit is ₹280", "i can only spend 280"):
            with self.subTest(words=words):
                parsed = local_search(spoken_request("dosa " + words))
                self.assertEqual((parsed.query, parsed.budget), ("dosa", 280))

    def test_ingredient_exclusions(self):
        for word in ("hold the", "leave out", "exclude", "skip"):
            self.assertEqual(local_search(spoken_request(f"dosa {word} groundnuts")).avoid, ["peanut"])
            self.assertIsNone(local_search(spoken_request(f"dosa {word} sesame")))

    async def test_no_decision_on_conflicting_requests(self):
        for phrase in ("order dosa or idli", "don't add anything", "never remove my dosa",
                       "what can you do", "do not swap it", "help me choose"):
            tool = AsyncMock()
            state = {"approval": "previous"}
            result = await turn(phrase, state, tool, str, str)
            self.assertEqual(result["status"], "clarify")
            self.assertNotIn("approval", state)
            tool.assert_not_awaited()

    @patch.dict("os.environ", GROQ_API_KEY="test")
    async def test_provider_choices_rechecked_against_initial_dishes(self):
        base = dict(name="Masala Dosa", price=200, allergens=[], veg_type="veg", dish_id="a")
        async def call(name, **args):
            if name == "view_cart":
                return dict(items=[], total=0, version=1, budget=500)
            self.assertEqual(name, "search_restaurants")
            dishes = []
            if not args["query"]:
                dishes = [base]
            elif args["query"] == "Masala Dosa":
                dishes = [base, dict(base, dish_id="b", name="Mysore Masala Dosa"),
                          dict(base, dish_id="c", price=401)]
            return {"restaurants": [{"matching_dishes": dishes}]}

        with patch("backend.app.genie.suggest", AsyncMock(return_value=Search(query="Masala Dosa"))):
            result = await turn("order a potato crepe under 350", {}, call, str, str)
        self.assertEqual(result["source"], "groq")
        self.assertEqual([d["dish_id"] for d in result["options"]], ["a"])
