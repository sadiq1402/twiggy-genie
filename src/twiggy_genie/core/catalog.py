from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.core.clock import now_ist
from twiggy_genie.core.common import allergy_warnings, dish_view, limits_of, tighten_cart
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.locks import per_user
from twiggy_genie.core.rules import Limits, is_open
from twiggy_genie.core.schemas import DishView, Menu, RestaurantHit, SearchQuery, SearchResult
from twiggy_genie.db import Dish, Restaurant, User

DISHES_PER_RESTAURANT = 3
CUISINES = (
    "Biryani",
    "Chinese",
    "Desserts",
    "Healthy",
    "North Indian",
    "Seafood",
    "South Indian",
    "Street Food",
)
# no dish or restaurant is named after these, so searching for them would find nothing
MEAL_WORDS = {"breakfast", "lunch", "dinner", "meal", "food", "snack", "snacks", "light"}


def _why_empty(
    user: User, max_price: int, blocked: set[str], prices: list[int], words: str, narrowed: bool
) -> str:
    # without this a caller cannot tell an allergy apart from a missing cuisine
    if prices:
        return f"Nothing at or under ₹{max_price}. The cheapest matching dish costs ₹{min(prices)}."
    if blocked:
        return f"Every matching dish is ruled out: {'; '.join(sorted(blocked))}."
    if words and narrowed:
        return (
            f"'{words}' is listed in {user.city}, but not with these filters. Search again with query "
            f"'{words}' alone before telling the user anything."
        )
    if words:
        return (
            f"No open restaurant in {user.city} has a dish matching '{words}'. If you search again without "
            f"those words, what you find is a substitute: say no dish is listed as '{words}', name the "
            "closest safe options and ask which the user wants before adding any. If the words only "
            "described a dish (filling, sweet), just search without them."
        )
    return (
        f"No open restaurant in {user.city} has a dish matching this search. "
        f"Cuisines: {', '.join(CUISINES)}. "
        "Search again with fewer filters before telling the user nothing fits."
    )


def _words(query: str | None) -> list[str]:
    return [word for word in (query or "").lower().split() if word not in MEAL_WORDS]


def _named(q: SearchQuery, dish: Dish, restaurant: Restaurant) -> bool:
    haystack = f"{dish.name} {restaurant.name} {restaurant.cuisine}".lower()
    return all(word in haystack for word in _words(q.query))


def _matches(q: SearchQuery, dish: Dish, restaurant: Restaurant, view: DishView) -> bool:
    cuisine = (q.cuisine or "").strip().lower()
    return (
        not (cuisine and cuisine not in MEAL_WORDS and restaurant.cuisine.lower() != cuisine)
        and not (q.min_rating is not None and restaurant.rating < q.min_rating)
        and not (q.veg_only and dish.veg_type != "veg")
        and not (q.min_spice is not None and dish.spice_level < q.min_spice)
        and not (q.max_spice is not None and dish.spice_level > q.max_spice)
        and not (q.max_eta_minutes is not None and view.eta_minutes > q.max_eta_minutes)
    )


@per_user
async def search(s: AsyncSession, user: User, q: SearchQuery) -> SearchResult:
    cart = await tighten_cart(s, user, q.limits)
    limits = limits_of(cart)
    # a stated cap replaces the profile budget as the default price filter
    max_price = q.max_price if q.max_price is not None else (limits.max_total or user.budget)
    if limits.max_total is not None:
        max_price = min(max_price, limits.max_total)

    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.city == user.city)
    )
    now = now_ist()
    found: dict[str, tuple[Restaurant, dict[str, DishView]]] = {}
    blocked: set[str] = set()
    too_dear: list[int] = []
    narrowed = False
    for dish, restaurant in (await s.execute(stmt)).all():
        if not is_open(restaurant, now) or not _named(q, dish, restaurant):
            continue
        view = dish_view(dish, user, restaurant, limits)
        fits = _matches(q, dish, restaurant, view)
        if not view.orderable:
            if fits:
                blocked.add(view.blocked_reason)
            continue
        if not fits:
            narrowed = True
            continue
        if dish.price > max_price:
            too_dear.append(dish.price)
            continue
        dishes = found.setdefault(restaurant.id, (restaurant, {}))[1]
        # the data repeats a dish name at different prices, so keep the best rated one
        if view.name not in dishes or view.rating > dishes[view.name].rating:
            dishes[view.name] = view

    hits = []
    for restaurant, dishes in found.values():
        best = sorted(dishes.values(), key=lambda d: (-d.rating, d.eta_minutes, d.price))
        hits.append(
            RestaurantHit(
                id=restaurant.id,
                name=restaurant.name,
                cuisine=restaurant.cuisine,
                rating=restaurant.rating,
                price_band=restaurant.price_band,
                dishes=best[:DISHES_PER_RESTAURANT],
            )
        )
    hits.sort(key=lambda h: (-h.dishes[0].rating, -h.rating, h.dishes[0].eta_minutes, h.id))
    return SearchResult(
        restaurants=hits[: q.limit],
        applied_limits=limits,
        max_price=max_price,
        warnings=allergy_warnings(user, limits)
        + (
            []
            if hits
            else [_why_empty(user, max_price, blocked, too_dear, " ".join(_words(q.query)), narrowed)]
        ),
    )


@per_user
async def menu(s: AsyncSession, user: User, restaurant_id: str, limits: Limits | None = None) -> Menu:
    restaurant = await s.get(Restaurant, restaurant_id)
    if not restaurant:
        raise CommerceError("not_found", f"No restaurant {restaurant_id}")
    cart = await tighten_cart(s, user, limits or Limits())
    limits = limits_of(cart)
    dishes = await s.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id))
    return Menu(
        restaurant_id=restaurant.id,
        name=restaurant.name,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=is_open(restaurant, now_ist()),
        dishes=[dish_view(d, user, restaurant, limits) for d in dishes],
        warnings=allergy_warnings(user, limits),
    )
