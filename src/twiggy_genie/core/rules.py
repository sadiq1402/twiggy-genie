import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from twiggy_genie.db import Dish, Restaurant

ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")
DIETS = ("veg", "jain", "eggetarian", "nonveg")

_SYNONYMS = {
    "peanut": ("peanut",),
    "groundnut": ("peanut",),
    "nut": ("peanut", "tree_nut"),
    "tree_nut": ("tree_nut",),
    "cashew": ("tree_nut",),
    "almond": ("tree_nut",),
    "walnut": ("tree_nut",),
    "pistachio": ("tree_nut",),
    "dairy": ("dairy",),
    "lactose": ("dairy",),
    "milk": ("dairy",),
    "gluten": ("gluten",),
    "wheat": ("gluten",),
    "soy": ("soy",),
    "soya": ("soy",),
    "soybean": ("soy",),
    "egg": ("egg",),
    "shellfish": ("shellfish",),
    "seafood": ("shellfish",),
    "prawn": ("shellfish",),
    "shrimp": ("shellfish",),
    "crab": ("shellfish",),
    "lobster": ("shellfish",),
    "jhinga": ("shellfish",),
    "kaju": ("tree_nut",),
    "badam": ("tree_nut",),
    "moongfali": ("peanut",),
    "mungfali": ("peanut",),
    "peanut butter": ("peanut",),
    "paneer": ("dairy",),
    "cheese": ("dairy",),
    "ghee": ("dairy",),
    "curd": ("dairy",),
    "dahi": ("dairy",),
    "doodh": ("dairy",),
    "butter": ("dairy",),
    "cream": ("dairy",),
    "yogurt": ("dairy",),
    "makhan": ("dairy",),
    "anda": ("egg",),
    "ande": ("egg",),
    "tofu": ("soy",),
    "maida": ("gluten",),
    "atta": ("gluten",),
}

MAX_AMOUNT = 1_000_000


def normalize_allergens(names: list[str]) -> tuple[set[str], set[str]]:
    known, unverifiable = set(), set()
    for name in names:
        key = name.strip().lower().replace("-", " ")
        if not key:
            continue
        key = key.replace("tree nut", "tree_nut")
        for suffix in (" allergy", " products", " product"):
            key = key.removesuffix(suffix)
        match = _SYNONYMS.get(key) or _SYNONYMS.get(key.removesuffix("s"))
        if match:
            known.update(match)
        else:
            unverifiable.add(key)
    return known, unverifiable


def _diet_allows(diet: str, dish: Dish) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    if diet == "jain":
        return dish.jain_friendly and dish.veg_type == "veg"
    return dish.veg_type == "veg"


class Limits(BaseModel):
    # a list because jain and eggetarian do not nest, so every stated diet applies
    diets: list[str] = Field(default_factory=list)
    exclude_allergens: list[str] = Field(default_factory=list)
    max_total: int | None = None

    @field_validator("max_total")
    @classmethod
    def clamp(cls, value: int | None) -> int | None:
        # a model may send a huge number to mean no cap, which would overflow the database column
        return None if value is None else min(value, MAX_AMOUNT)

    def tighten(self, other: "Limits") -> "Limits":
        caps = [c for c in (self.max_total, other.max_total) if c is not None]
        return Limits(
            diets=list(dict.fromkeys(self.diets + other.diets)),
            exclude_allergens=sorted(set(self.exclude_allergens) | set(other.exclude_allergens)),
            max_total=min(caps) if caps else None,
        )


def block_reason(dish: Dish, diet: str, allergens: list[str], limits: Limits) -> str | None:
    for required in [diet, *limits.diets]:
        if not _diet_allows(required, dish):
            return f"not allowed on a {required} diet"
    avoid, unverifiable = normalize_allergens([*allergens, *limits.exclude_allergens])
    found = sorted(avoid & set(dish.allergens))
    if found:
        return f"contains {', '.join(found)}"
    # the data cannot check these, but a dish named for one is certainly unsafe
    for word in sorted(unverifiable):
        if re.search(rf"\b{re.escape(word.removesuffix('s'))}", dish.name.lower()):
            return f"is named for {word}"
    return None


def is_open(restaurant: Restaurant, now: datetime) -> bool:
    if not restaurant.is_open:
        return False
    start, end = restaurant.open_hours.split("-")
    clock = now.strftime("%H:%M")
    if start <= end:
        return start <= clock < end
    return clock >= start or clock < end
