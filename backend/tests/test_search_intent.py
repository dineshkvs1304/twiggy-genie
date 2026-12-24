import unittest

from backend.app.genie import matches_query


class SearchIntentTests(unittest.TestCase):
    restaurant = {"name": "Biryani Hub 96", "cuisine": "North Indian"}
    roll = {"name": "Chicken Kathi Roll"}

    def test_split_terms_do_not_substitute_a_different_dish(self):
        self.assertFalse(matches_query("chicken biryani", self.restaurant, self.roll))

    def test_dish_with_variant(self):
        dish = {"name": "Hyderabadi Chicken Biryani (Regular)"}
        self.assertTrue(matches_query("chicken biryani", self.restaurant, dish))

    def test_restaurant_and_cuisine_queries(self):
        for query in ("biryani hub 96", "north indian", ""):
            self.assertTrue(matches_query(query, self.restaurant, self.roll))

    def test_store_number_is_not_a_prefix(self):
        self.assertFalse(matches_query("biryani hub 9", self.restaurant, self.roll))
