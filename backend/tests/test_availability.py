from types import SimpleNamespace as Record
from unittest import TestCase

from backend.app.recovery import Explain, alternative_rank, diagnose, explain, nearby_name


class AvailabilityTests(TestCase):
    def setUp(self):
        self.cart = Record(budget=600, total=100)
        self.user = Record(diet="veg", budget=600, allergens=["peanut"])
        self.store = Record(city="Delhi", name="Cafe 8", cuisine="Healthy", is_open=True)

    def dish(self, name="Rice", price=260, tags=None, diet="veg", eta=20):
        dish = Record(name=name, price=price, allergens=tags or [], veg_type=diet,
                      spice_level=2, jain_friendly=False)
        return self.store, dish, eta

    def assess(self, *rows, query="rice", **kwargs):
        body = Explain(request=dict(query=query, **kwargs))
        return diagnose(self.user, "Delhi", self.cart, body, rows)

    def test_minimum_preserves_all_constraints(self):
        rows = [self.dish(tags=["peanut"], price=50), self.dish(diet="egg", price=80),
                self.dish(price=100, eta=45), self.dish(tags=["soy"], price=90), self.dish()]
        result = self.assess(*rows, minutes=25, avoid=["soy"], quantity=2)
        self.assertEqual(result.minimum_total, 520)
        self.assertEqual(result.available, 500)
        self.assertEqual(result.reasons, ["BUDGET_LIMIT"])

    def test_simultaneous_constraints(self):
        result = self.assess(self.dish(tags=["peanut"], eta=40), self.dish(diet="nonveg"),
                             self.dish(name="Dosa"), quantity=2, minutes=25)
        self.assertCountEqual(result.reasons, ["DIET_CONFLICT", "ALLERGEN_CONFLICT", "ETA_LIMIT", "BUDGET_LIMIT"])
        self.assertIsNone(result.minimum_total)
        self.assertEqual(result.alternative_minimum, 520)
        self.assertIn("alternative", explain(result.model_dump(), "rice"))

    def test_no_invented_price(self):
        result = self.assess(self.dish(tags=["peanut"]), query="biryani")
        self.assertEqual(result.reasons, ["NO_LOCAL_MATCH"])
        self.assertIsNone(result.alternative_minimum)

    def test_never_guess_a_different_branch(self):
        self.assertIsNone(nearby_name("Dosa Junction 7", {"Dosa Junction 97"}))
        self.assertEqual(nearby_name("Dosa Juncton 7", {"Dosa Junction 7"}), "Dosa Junction 7")

    def test_similar_name_requires_eligible_menu(self):
        body = Explain(request={"query": "cafe 8"}, restaurant=True)
        self.store.is_open = False
        result = diagnose(self.user, "Delhi", self.cart, body, [self.dish()])
        self.assertEqual(result.reasons, ["RESTAURANT_CLOSED"])
        self.assertIsNone(result.similar_restaurant)

    def test_named_food_before_price(self):
        base = dict(cuisine="North Indian", eta_minutes=30, dish_id="D0001")
        near = dict(base, name="Paneer Tikka", price=200)
        cheap = dict(base, name="Dal", price=90)
        self.assertLess(alternative_rank(near, {"paneer"}, None), alternative_rank(cheap, {"paneer"}, None))
