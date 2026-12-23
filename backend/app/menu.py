"""Read-only catalogue views shared by HTTP and future MCP adapters."""
from pydantic import BaseModel, ConfigDict, computed_field
from sqlalchemy import select

from .discovery import distance_km, travel_minutes
from .policy import evaluate
from .models import Dish, Restaurant


class RestaurantInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool


class MenuItem(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    conflicting_allergens: list[str]
    prep_minutes: int
    eta_minutes: int | None
    blocked_reasons: list[str]

    @computed_field
    @property
    def eligible(self) -> bool:
        return not self.blocked_reasons


class Menu(BaseModel):
    restaurant: RestaurantInfo
    distance_km: float | None
    eligible_count: int
    dishes: list[MenuItem]


def describe(user, restaurant, dish, travel):
    decision = evaluate(user, restaurant, dish, in_city=travel is not None)
    return MenuItem(
        dish_id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name,
        price=dish.price, rating=dish.rating, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
        allergens=dish.allergens, conflicting_allergens=decision.conflicts,
        prep_minutes=dish.prep_minutes, blocked_reasons=decision.reasons,
        eta_minutes=None if travel is None or not restaurant.is_open else dish.prep_minutes + travel,
    )


def get_menu(db, user, address, restaurant_id):
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        return None
    distance = distance_km(address, restaurant) if address.city == restaurant.city else None
    travel = None if distance is None else travel_minutes(distance)
    query = select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
    items = [describe(user, restaurant, dish, travel) for dish in db.scalars(query)]
    return Menu(restaurant=RestaurantInfo.model_validate(restaurant),
                distance_km=None if distance is None else round(distance, 3),
                eligible_count=sum(item.eligible for item in items), dishes=items)


def dish_menu(db, user, address, dish_id):
    dish = db.get(Dish, dish_id)
    if dish is None:
        return None, []
    menu = get_menu(db, user, address, dish.restaurant_id)
    target = next(item for item in menu.dishes if item.dish_id == dish_id)
    return target, [item for item in menu.dishes if item.eligible and item.dish_id != dish_id]


def alternatives(target, candidates, less_spicy, max_price):
    choices = [item for item in candidates
               if (not less_spicy or item.spice_level < target.spice_level)
               and (max_price is None or item.price <= max_price)]
    return sorted(choices, key=lambda d: (abs(target.spice_level - d.spice_level),
                                         abs(target.price - d.price), -d.rating, d.dish_id))
