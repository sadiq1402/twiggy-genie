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


def _matches(q: SearchQuery, dish: Dish, restaurant: Restaurant, view: DishView) -> bool:
    haystack = f"{dish.name} {restaurant.name} {restaurant.cuisine}".lower()
    return (
        view.orderable
        and all(word in haystack for word in (q.query or "").lower().split())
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
        .where(Restaurant.city == user.city, Dish.price <= max_price)
    )
    if q.cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(q.cuisine.strip()))
    if q.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= q.min_rating)

    now = now_ist()
    found: dict[str, tuple[Restaurant, dict[str, DishView]]] = {}
    for dish, restaurant in (await s.execute(stmt)).all():
        if not is_open(restaurant, now):
            continue
        view = dish_view(dish, user, restaurant, limits)
        if not _matches(q, dish, restaurant, view):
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
        warnings=allergy_warnings(user, limits),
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
