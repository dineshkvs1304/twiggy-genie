from unittest import TestCase, IsolatedAsyncioTestCase
from backend.app.genie import turn
from backend.app.planner import optimise, parse_group
from backend.app.followups import cart_edit


def dish(name, price, rating, eta, tags=()):
    return dict(dish_id=name, name=name, price=price, rating=rating, eta_minutes=eta,
                allergens=list(tags), spice_level=2, jain_friendly=False, veg_type="veg")


class PlanningTests(TestCase):
    def setUp(self):
        self.rows = [dish("Dosa", 100, 4, 20), dish("Veg Thali", 160, 5, 14),
                     dish("Idli Sambar", 130, 3, 10), dish("Chocolate Brownie", 30, 5, 2)]

    def test_best_combination(self):
        plan, floor = optimise(self.rows, "best", 4, 460)
        self.assertEqual([(d["name"], n) for d, n in plan], [("Dosa", 3), ("Veg Thali", 1)])
        self.assertEqual(floor, 400)

    def test_modes(self):
        for mode, item in [("best", "Veg Thali"), ("cheapest", "Dosa"), ("fastest", "Idli Sambar")]:
            plan, _ = optimise(self.rows, mode, 2, 500)
            self.assertEqual((plan[0][0]["name"], plan[0][1]), (item, 2))

    def test_exact_limit(self):
        self.assertEqual(optimise(self.rows, "best", 4, 399), ([], 400))
        self.assertEqual(optimise(self.rows, "best", 4, 400)[0][0][1], 4)

    def test_invalid_group(self):
        for text in ["plan dinner for 15", "plan dinner for 2 without sesame", "plan dinner for 3 with pork"]:
            with self.assertRaises(ValueError):
                parse_group(text)

    def test_ambiguous_cart_edit(self):
        self.assertEqual(cart_edit("remove dosa", self.rows + [dish("Masala Dosa", 200, 5, 20)]),
                         ("ambiguous", None))
        self.assertEqual(cart_edit("remove the second item", self.rows), ("remove it", self.rows[1]))
        self.assertEqual(cart_edit("make the idli two", self.rows), ("make it two", self.rows[2]))


class FollowupTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = {}
        self.calls = []
        self.version = 1

    async def tool(self, name, **args):
        self.calls.append((name, args))
        if name == "view_cart":
            return dict(version=self.version, total=0, remaining=1000, budget=1000, items=[])
        if name == "search_restaurants":
            rows = [dish("Plain Dosa", 110, 4, 21), dish("Rava Dosa", 120, 4.2, 15),
                    dish("Idli", 95, 4.3, 18), dish("Veg Thali", 60, 5, 12, ["peanut"])]
            return dict(restaurants=[dict(name="Kitchen", matching_dishes=rows)])
        if name == "add_to_cart":
            return {}
        if name == "preview_order":
            return dict(items=[dict(quantity=2, name="Rava Dosa")], total=240, eta_minutes=15, confirmation_id="id")
        self.fail(name)

    async def ask(self, text):
        return await turn(text, self.state, self.tool, str, str)

    async def test_long_conversation(self):
        await self.ask("show me dosa under 250 without peanuts")
        await self.ask("which one is fastest?")
        self.assertIn("4.2", (await self.ask("what about its rating?"))["reply"])
        self.assertIn("Cross-contact", (await self.ask("does it contain peanuts?"))["reply"])
        self.assertIn("₹10", (await self.ask("why this one"))["reply"])
        self.assertEqual((await self.ask("give me three if they fit my budget"))["status"], "clarify")
        self.assertEqual((await self.ask("give me two"))["status"], "preview")
        self.assertEqual(self.calls[-2][1]["dish_id"], "Rava Dosa")
        self.assertEqual(self.calls[-2][1]["max_total"], 250)

    async def test_alternatives_keep_exclusions(self):
        await self.ask("show me dosa without peanuts under 250")
        result = await self.ask("anything else?")
        self.assertEqual([d["name"] for d in result["options"]], ["Idli"])

    async def test_group_preserves_constraints(self):
        await self.ask("plan a veg dinner for four under 500 without peanuts within 25 minutes")
        result = await self.ask("cheapest")
        self.assertIn("₹380 total", result["reply"])
        self.assertEqual(self.calls[-1][1]["max_eta"], 25)
        self.assertEqual(self.state["meal"]["args"]["quantities"], {"Idli": 4})
        self.version += 1
        self.assertEqual((await self.ask("add all"))["status"], "clarify")
        self.assertFalse(any("add" in name for name, _ in self.calls))

    async def test_cheaper_cart_line_preserves_dish_and_allergies(self):
        row = {**dish("Rava Dosa (Large)", 165, 4.4, 20), "quantity": 2, "line_total": 330}
        cart = dict(version=1, budget=500, remaining=170, total=330, items=[row])
        self.state["preferences"] = {row["dish_id"]: {"avoid": ["peanut"]}}
        async def call(name, **args):
            if name == "view_cart":
                return cart
            if name == "replace_cart_item":
                self.assertEqual(args["replacement_id"], "Rava Dosa")
                self.assertEqual(args["dish_id"], row["dish_id"])
                return {}
            return await self.tool(name, **args)
        result = await turn("make the first one cheaper", self.state, call, str, str)
        self.assertEqual(result["status"], "preview")
        self.assertIn("₹90", result["reply"])
        self.assertEqual(self.state["preferences"]["Rava Dosa"], {"avoid": ["peanut"]})
        result = await turn("how long will it take?", self.state, call, str, str)
        self.assertIn("20 min", result["reply"])
        self.assertNotIn("approval", self.state)
