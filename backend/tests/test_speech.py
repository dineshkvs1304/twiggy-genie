from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call

from backend.app.genie import Rejected, turn
from backend.app.genie_intent import local_search, spoken_request
from backend.app.hinglish import normalize
from backend.app.speech import conversational


class SpokenOrders(IsolatedAsyncioTestCase):
    async def ask(self, message, **state):
        self.tool = AsyncMock(return_value={"status": "CANCELLED"})
        return await turn(message, state, self.tool, str, str)

    async def test_meal_requests_discard_previous_approval(self):
        pick = {"name": "Dosa", "price": 180, "dish_id": "D0001"}
        for phrase in ("recommend for me", "Hey Genie, could you recommend something for me?",
                       "mere liye kuch suggest karo", "I'm hungry", "suggest something"):
            with self.subTest(phrase=phrase):
                tool = AsyncMock(side_effect=[
                    {"items": [], "version": 1},
                    {"version": 1, "picks": [pick], "meal": "Lunch"},
                ])
                state = {"approval": "prior-preview"}
                reply = await turn(phrase, state, tool, str, str)
                self.assertEqual(reply["source"], "meal")
                self.assertEqual(reply["options"], [pick])
                self.assertEqual((await turn("yes", state, tool, str, str))["status"], "clarify")
                self.assertEqual(tool.await_args_list, [call("view_cart"), call("get_recommendations")])

    def test_names_and_portions(self):
        for text, count in [("hey geine ,, order vada pav", 1),
                            ("can you order me two wada pavs please", 2),
                            ("i'd like to order a vadapav", 1),
                            ("mere liye ek वड़ा पाव order kar do", 1)]:
            with self.subTest(text=text):
                intent = normalize(spoken_request(conversational(text)))
                self.assertTrue(intent.startswith("order "))
                request = local_search(intent)
                self.assertEqual((request.query, request.quantity), ("vada pav", count))

    async def test_explicit_cancel(self):
        for phrase in ("cancle the order", "hey genie, please cancel my order!",
                       "could you cancel the order please?", "order cancel kar do",
                       "मेरा ऑर्डर कैंसिल कर दो"):
            with self.subTest(phrase=phrase):
                result = await self.ask(phrase, order="mine")
                self.tool.assert_awaited_once_with("cancel_order", order_id="mine")
                self.assertIn("cancelled", result["reply"])

    async def test_preview_wins_over_earlier_order(self):
        result = await self.ask("cancel the order", approval="pending", order="old")
        self.assertEqual(result["status"], "stopped")
        self.tool.assert_not_awaited()

    async def test_cancellation_requires_a_target(self):
        result = await self.ask("cancle the order")
        self.assertEqual(result["status"], "clarify")
        self.tool.assert_not_awaited()

    async def test_no_accidental_cancellation(self):
        for text in ("don't cancel the order", "can i cancel the order?", "cancel it",
                     "cancel the order and order dosa", "order cancel mat karo"):
            with self.subTest(text=text):
                result = await self.ask(text, order="mine")
                self.assertEqual(result["status"], "clarify")
                self.tool.assert_not_awaited()

    async def test_no_fuzzy_consent(self):
        for text in ("hey geine, yes", "yes please", "yes but don't order"):
            tool = AsyncMock(return_value={"items": [], "version": 1, "budget": 500, "total": 0,
                                           "restaurants": []})
            await turn(text, {"approval": "secret"}, tool, str, str)
            self.assertFalse(any(c.args[0] == "place_order" for c in tool.await_args_list))

    async def test_too_late(self):
        tool = AsyncMock(side_effect=[Rejected(), {"status": "OUT_FOR_DELIVERY"}])
        result = await turn("cancel the order", {"order": "mine"}, tool, str, str)
        self.assertIn("after dispatch", result["reply"])
        self.assertEqual(tool.await_args_list, [call("cancel_order", order_id="mine"),
                                               call("track_order", order_id="mine")])

    async def test_tracking(self):
        for text in ("where's my food?", "when will my order arrive?", "mera order kab aayega"):
            await self.ask(text, order="mine")
            self.tool.assert_awaited_once_with("track_order", order_id="mine")

    def test_regional_dishes(self):
        for phrase, expected in [("masala dosai", "masala dosa"), ("idly sambhar", "idli sambar"),
                                 ("phuchka", "pani puri"), ("gol gappe", "pani puri"),
                                 ("छोले भटूरे", "chole bhature"), ("आलू पराठा", "aloo paratha"),
                                 ("paneer biriyani", "paneer biryani"), ("ras malai", "rasmalai")]:
            with self.subTest(phrase=phrase):
                self.assertEqual(conversational("order " + phrase), "order " + expected)
