from pydantic import BaseModel, Field

from twiggy_genie.core.rules import Limits


class DishView(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int
    orderable: bool = True
    blocked_reason: str | None = None


class RestaurantHit(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    price_band: int
    dishes: list[DishView]


class SearchQuery(BaseModel):
    query: str | None = None
    cuisine: str | None = None
    veg_only: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_eta_minutes: int | None = None
    limits: Limits = Field(default_factory=Limits)
    limit: int = Field(default=5, ge=1, le=50)


class SearchResult(BaseModel):
    restaurants: list[RestaurantHit]
    applied_limits: Limits
    max_price: int
    warnings: list[str]


class Menu(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    dishes: list[DishView]
    warnings: list[str]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    blocked_reason: str | None = None


class CartView(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None
    limits: Limits
    budget: int
    over_budget: bool
    high_value: bool
    warnings: list[str]
