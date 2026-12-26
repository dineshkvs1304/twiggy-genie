from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .catalogue import normalize_allergens

CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.209), "Hyderabad": (17.385, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128, repr=False)


class Profile(Input):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    city: str
    allergens: list[str] = Field(default_factory=list, max_length=30)
    budget: int = Field(default=500, strict=True, ge=1, le=100000)
    address: str = Field(default="", max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def city_name(cls, value):
        city = value.strip().title()
        if city not in CENTRES:
            raise ValueError("Unsupported city")
        return city

    @field_validator("allergens")
    @classmethod
    def canonical(cls, values):
        aliases = {"peanuts": "peanut", "milk": "dairy", "eggs": "egg",
                   "tree nuts": "tree_nut", "soya": "soy", "groundnut": "peanut",
                   "groundnuts": "peanut", "moongfali": "peanut"}
        keys = [v.strip().casefold() for v in values]
        return normalize_allergens([aliases.get(k, k) for k in keys])

    @model_validator(mode="after")
    def coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply both coordinates")
        return self

    def apply(self, user, address):
        user.diet, user.allergens, user.budget = self.diet, self.allergens, self.budget
        address.city = self.city
        address.address = self.address.strip() or f"{self.city} city centre"
        address.lat, address.lng = CENTRES[self.city] if self.lat is None else (self.lat, self.lng)


class Signup(Profile, Credentials):
    pass
