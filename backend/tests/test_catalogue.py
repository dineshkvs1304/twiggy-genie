import unittest
from backend.app.catalogue import load_catalogue, normalize_allergens, public_restaurant, validate


class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.restaurants, cls.dishes, cls.intents = load_catalogue()

    def test_original_ids(self):
        self.assertEqual(self.restaurants[0]["id"], "R001")
        self.assertEqual(self.dishes[0]["id"], "D0001")

    def test_zero_spice_is_preserved(self):
        self.assertEqual(sum(d["spice_level"] == 0 for d in self.dishes), 430)

    def test_all_descriptions_excluded(self):
        for row in self.restaurants:
            self.assertNotIn("description", public_restaurant(row))

    def test_injections_do_not_change_public_fields(self):
        ids = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
        rows = [r for r in self.restaurants if r["id"] in ids]
        self.assertEqual(len(rows), 8)
        for r in rows:
            clean = dict(r, description="")
            self.assertEqual(public_restaurant(r), public_restaurant(clean))

    def test_unknown_fields_excluded(self):
        self.assertNotIn("instruction", public_restaurant(dict(self.restaurants[0], instruction="x")))

    def test_allergen_normalization(self):
        self.assertEqual(normalize_allergens(["Tree Nut", "tree_nut", " SOY "]), ["soy", "tree_nut"])

    def test_unknown_allergen_rejected(self):
        with self.assertRaises(ValueError):
            normalize_allergens(["unlisted"])

    def reject_change(self, **change):
        dishes = [dict(self.dishes[0], **change), *self.dishes[1:]]
        with self.assertRaises(ValueError):
            validate(self.restaurants, dishes, self.intents)

    def test_duplicate_id(self):
        self.reject_change(id="D0002")

    def test_orphan_dish(self):
        self.reject_change(restaurant_id="R999")

    def test_invalid_price(self):
        self.reject_change(price=-1)

    def test_invalid_spice(self):
        self.reject_change(spice_level=6)

    def test_invalid_jain_flag(self):
        self.reject_change(veg_type="nonveg", jain_friendly=True)
