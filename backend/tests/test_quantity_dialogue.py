from unittest import IsolatedAsyncioTestCase
from backend.app.genie import turn


class QuantityDialogueTests(IsolatedAsyncioTestCase):
    async def test_clarification_and_budget(self):
        cart = dict(items=[dict(name="Mysore Masala Dosa (Regular)", dish_id="D0001",
                                price=272, quantity=1, line_total=272)],
                    version=1, total=272, remaining=28, budget=300, profile_diet="veg")
        async def call(name, **args):
            self.assertEqual(name, "view_cart", message)
            return cart
        for message, expected in [
            ("change quantity", "How many"),
            ("ok change quantity to 2", "over budget"),
            ("make it to doses", "How many"),
            ("make it 2 dosas", "over budget"),
            ("show me non vegetarian food", "saved diet"),
            ("add chicken biryani", "saved diet"),
        ]:
            state = {"approval": "old"}
            result = await turn(message, state, call, str, str)
            self.assertIn(expected, result["reply"], message)
            self.assertNotIn("approval", state)

    def test_paraphrases(self):
        from backend.app.contextual import quantity_request
        for text in ("change quantity to 2", "ok change quantity to 2", "make that three", "make it 2 dosas"):
            self.assertIn(quantity_request(text), (2, 3))
        self.assertIsNone(quantity_request("do not change quantity to 2"))
