from pydantic import BaseModel, Field, field_validator

from twiggy_genie.core.rules import MAX_AMOUNT, Limits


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

    @field_validator("max_price")
    @classmethod
    def clamp(cls, value: int | None) -> int | None:
        return None if value is None else min(value, MAX_AMOUNT)


class SearchResult(BaseModel):
    restaurants: list[RestaurantHit]
    applied_limits: Limits
    max_price: int
    warnings: list[str]


class Suggestion(BaseModel):
    dish_id: str
    name: str
    restaurant_name: str
    price: int
    eta_minutes: int


class Suggestions(BaseModel):
    label: str
    dishes: list[Suggestion]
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
    veg_type: str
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


class Preview(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    cart: CartView
    total: int
    eta_minutes: int
    address: str
    high_value: bool
    warnings: list[str]


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int


class OrderView(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    items: list[OrderLine]
    total: int
    status: str
    eta_minutes: int
    address: str
    placed_at: str
