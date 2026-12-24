import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi import HTTPException

from backend.app.genie_intent import local_search, spoken_request
from backend.app.hinglish import normalize
from backend.app.limits import Window, password_check


class LimitTests(unittest.TestCase):
    def test_burst_does_not_oversubscribe(self):
        window = Window(5, clock=lambda: 0)
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(window.retry_after, range(100)))
        self.assertEqual(results.count(0), 5)
        self.assertEqual(results.count(60), 95)

    def test_expiry_and_account_isolation(self):
        now = 0
        window = Window(90, clock=lambda: now)
        with patch("backend.app.limits.password_requests", window):
            for _ in range(10):
                with password_check("First@example.org"):
                    pass
            now = 59.5
            with self.assertRaises(HTTPException) as error:
                with password_check("first@example.org"):
                    self.fail()
            self.assertEqual(error.exception.status_code, 429)
            self.assertEqual(error.exception.headers["Retry-After"], "1")
            with password_check("second@example.org"):
                pass
            now = 60
            with password_check("first@example.org"):
                pass


class SpokenConstraints(unittest.TestCase):
    def parse(self, message):
        return local_search(normalize(spoken_request(message)))

    def test_example(self):
        result = self.parse("order something spicy under ₹300 that arrives in 30 minutes, no peanuts, i’m vegetarian")
        self.assertEqual((result.query, result.budget, result.minutes), ("", 300, 30))
        self.assertTrue(result.veg and result.spicy)
        self.assertEqual(result.avoid, ["peanut"])

    def test_allergy_lists_are_not_meal_requests(self):
        for phrase in ("i'm allergic to peanuts and milk", "avoid peanuts or dairy", "no peanut, milk"):
            with self.subTest(phrase=phrase):
                result = self.parse("order dosa " + phrase)
                self.assertEqual(result.avoid, ["peanut", "dairy"])
                self.assertEqual(result.query, "dosa")

    def test_unknown_allergen_requires_clarification(self):
        self.assertEqual(spoken_request("order dosa without peanuts and sesame"), "unsupported negation")

    def test_stricter_limits_survive(self):
        result = self.parse("i need dosa within half an hour under rs. 500 under ₹250 in 20 minutes")
        self.assertEqual((result.query, result.budget, result.minutes), ("dosa", 250, 20))
