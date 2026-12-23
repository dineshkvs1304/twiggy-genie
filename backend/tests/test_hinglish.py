from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from backend.app.genie import turn
from backend.app.genie_intent import local_search
from backend.app.hinglish import normalize


class HinglishTests(IsolatedAsyncioTestCase):
    def test_spoken_constraints(self):
        request = local_search(normalize(
            "mujhe 300 rupaye ke andar 30 minute mein kuch teekha veg dikhao bina moongfali ke"))
        self.assertEqual((request.budget, request.minutes, request.avoid), (300, 30, ["peanut"]))
        self.assertTrue(request.spicy and request.veg)

    def test_hindi_numerals(self):
        request = local_search(normalize("मुझे ३०० रुपये के अंदर वेज डोसा दिखाओ"))
        self.assertEqual((request.budget, request.query, request.veg), (300, "dosa", True))

    def test_allergen_word_order(self):
        for text in ("bina doodh ke dosa", "doodh ke bina dosa", "बिना दूध के डोसा"):
            self.assertEqual(local_search(normalize(text)).avoid, ["dairy"])

    def test_quantity(self):
        request = local_search(normalize("do masala dosa order karo"))
        self.assertEqual((request.query, request.quantity), ("masala dosa", 2))
        self.assertEqual(normalize("isko teen kar do"), "make it 3")

    def test_unknown_allergen(self):
        self.assertIsNone(local_search(normalize("bina sesame ke dosa")))

    def test_followups(self):
        for text, command in [("dusra wala", "add option 2"), ("aur sasta", "cheaper"),
                              ("कार्ट दिखाओ", "cart"), ("mera order kahan hai", "track my order"),
                              ("kam teekha karo", "swap it for something less spicy")]:
            self.assertEqual(normalize(text), command)

    async def test_mixed_approval_never_places(self):
        for text in ("haan lekin nahi", "haan order mat karo", "हाँ नहीं", "yes but wait"):
            state = {"approval": "secret"}
            async def call(name, **args):
                self.assertIn(name, {"view_cart", "search_restaurants"})
                return dict(items=[], total=0, budget=500, remaining=500, version=0, restaurants=[])
            with patch("backend.app.genie.suggest", AsyncMock(return_value=None)):
                await turn(text, state, call, str, str)
            self.assertNotIn("approval", state)

    async def test_approval_needs_preview(self):
        call = AsyncMock()
        result = await turn("हां।", {}, call, str, str)
        self.assertEqual(result["status"], "clarify")
        call.assert_not_called()

    async def test_decline_clears_pending(self):
        state = {"approval": "secret", "high": True}
        result = await turn("नहीं", state, AsyncMock(), str, str)
        self.assertEqual(result["status"], "stopped")
        self.assertFalse(state)

    async def test_second_approval(self):
        call = AsyncMock(return_value=dict(order_id="test", total=2300, status="PLACED"))
        state = {"approval": "rotated", "high": True}
        await turn("haan", state, call, str, str)
        call.assert_awaited_once_with("place_order", confirmation_id="rotated", acknowledge_high_value=True)
