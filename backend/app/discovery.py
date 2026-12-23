"""Restaurant discovery against the authenticated user's delivery address."""
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .models import Dish, Restaurant

from .policy import evaluate

SPEED_KMH = 24


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field("", max_length=120)
    cuisine: str = Field("", max_length=60)
    veg: bool | None = None
    max_price: int | None = Field(None, ge=1)
    min_rating: float = Field(0, ge=0, le=5)
    max_eta: int | None = Field(None, ge=1)
    max_distance_km: float | None = Field(None, ge=0, allow_inf_nan=False)
    min_spice: int = Field(0, ge=0, le=5)
    max_spice: int = Field(5, ge=0, le=5)
    sort: Literal["eta", "price", "rating", "distance"] = "eta"
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=20)

    @model_validator(mode="after")
    def check_range(self):
        if self.min_spice > self.max_spice:
            raise ValueError("Inverted spice range")
        return self


def distance_km(origin, destination):
    a, b, c, d = map(radians, (origin.lat, origin.lng, destination.lat, destination.lng))
    h = sin((c - a) / 2)**2 + cos(a) * cos(c) * sin((d - b) / 2)**2
    return 12742 * asin(sqrt(min(1, h)))


def travel_minutes(distance):
    return ceil(60 * distance / SPEED_KMH)


def discover(db, user, address, filters):
    cap = min(user.budget, filters.max_price or user.budget)
    stmt = select(Restaurant, Dish).join(Dish).where(
        Restaurant.city == address.city, Restaurant.is_open.is_(True),
        Restaurant.rating >= filters.min_rating, Dish.price <= cap,
        Dish.spice_level.between(filters.min_spice, filters.max_spice),
    )
    if filters.cuisine:
        stmt = stmt.where(Restaurant.cuisine.icontains(filters.cuisine, autoescape=True))
    if filters.veg is not None:
        stmt = stmt.where(Dish.veg_type == "veg" if filters.veg else Dish.veg_type != "veg")

    terms = filters.query.casefold().split()
    groups = {}
    distances = {}
    for restaurant, dish in db.execute(stmt):
        if evaluate(user, restaurant, dish, in_city=restaurant.city == address.city).reasons:
            continue
        text = f"{restaurant.name} {restaurant.cuisine} {dish.name}".casefold()
        if any(term not in text for term in terms):
            continue
        rid = restaurant.id
        if rid not in distances:
            distances[rid] = distance_km(address, restaurant)
        distance = distances[rid]
        if filters.max_distance_km is not None and distance > filters.max_distance_km:
            continue
        eta = dish.prep_minutes + travel_minutes(distance)
        if filters.max_eta is not None and eta > filters.max_eta:
            continue
        if rid not in groups:
            groups[rid] = dict(restaurant_id=rid, name=restaurant.name, city=restaurant.city,
                               cuisine=restaurant.cuisine, rating=restaurant.rating,
                               distance_km=round(distance, 3), matching_dishes=[])
        groups[rid]["matching_dishes"].append(dict(
            dish_id=dish.id, name=dish.name, price=dish.price, rating=dish.rating,
            veg_type=dish.veg_type, jain_friendly=dish.jain_friendly, allergens=dish.allergens,
            spice_level=dish.spice_level, prep_minutes=dish.prep_minutes, eta_minutes=eta,
        ))

    results = list(groups.values())
    for item in results:
        dishes = item["matching_dishes"]
        dishes.sort(key=lambda d: (d["eta_minutes"], d["price"], d["dish_id"]))
        item["eta_minutes"] = dishes[0]["eta_minutes"]
        item["min_price"] = min(d["price"] for d in dishes)
    field = {"eta": "eta_minutes", "price": "min_price", "rating": "rating",
             "distance": "distance_km"}[filters.sort]
    direction = -1 if filters.sort == "rating" else 1
    results.sort(key=lambda r: (direction * r[field], r["restaurant_id"]))
    return dict(total=len(results), effective_max_price=cap,
                restaurants=results[filters.offset:filters.offset + filters.limit])
