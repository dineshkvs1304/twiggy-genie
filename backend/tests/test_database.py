import unittest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from backend.app.database import engine
from backend.app.models import Address, Cart, CartItem, Dish, Restaurant, User


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(engine().dispose)
        self.db = Session(engine())
        self.addCleanup(self.db.close)

    def test_catalogue(self):
        for model, expected in [(Restaurant, 120), (Dish, 3000)]:
            self.assertEqual(self.db.scalar(select(func.count()).select_from(model)), expected)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Dish)
                                       .where(Dish.spice_level == 0)), 430)
        self.assertEqual(self.db.get(Dish, "D0001").restaurant_id, "R001")

    def user(self):
        user = User(diet="veg", budget=500)
        self.db.add(user)
        self.db.flush()
        return user.id

    def test_single_default_address(self):
        uid = self.user()
        for label in ("Home", "Office"):
            self.db.add(Address(user_id=uid, city="Pune", address="Demo", label=label,
                                lat=18.52, lng=73.85, is_default=True))
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_zero_quantity(self):
        uid = self.user()
        self.db.add(Cart(user_id=uid))
        self.db.flush()
        self.db.add(CartItem(user_id=uid, dish_id="D0001", quantity=0))
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_invalid_diet(self):
        self.db.add(User(diet="unknown", budget=500))
        with self.assertRaises(IntegrityError):
            self.db.flush()
