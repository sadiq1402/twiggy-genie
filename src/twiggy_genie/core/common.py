from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.core.geo import eta_minutes, haversine_km
from twiggy_genie.core.rules import Limits, block_reason, normalize_allergens
from twiggy_genie.core.schemas import DishView
from twiggy_genie.db import Cart, Dish, Restaurant, User

HIGH_VALUE = 2000


async def get_cart(s: AsyncSession, user: User) -> Cart:
    cart = await s.get(Cart, user.id, populate_existing=True)
    if not cart:
        cart = Cart(user_id=user.id, limit_diets=[], limit_exclude_allergens=[])
        s.add(cart)
        await s.commit()
    return cart


def limits_of(cart: Cart) -> Limits:
    return Limits(
        diets=cart.limit_diets,
        exclude_allergens=cart.limit_exclude_allergens,
        max_total=cart.limit_max_total,
    )


def store_limits(cart: Cart, limits: Limits) -> None:
    cart.limit_diets = limits.diets
    cart.limit_exclude_allergens = limits.exclude_allergens
    cart.limit_max_total = limits.max_total


async def tighten_cart(s: AsyncSession, user: User, limits: Limits) -> Cart:
    cart = await get_cart(s, user)
    store_limits(cart, limits_of(cart).tighten(limits))
    # committed on its own so a stated limit sticks even if the action it came with is rejected
    await s.commit()
    return cart


def allergy_warnings(user: User, limits: Limits) -> list[str]:
    _, unknown = normalize_allergens([*user.allergens, *limits.exclude_allergens])
    return [
        f"Dish data cannot verify '{name}'. Check with the user before ordering." for name in sorted(unknown)
    ]


def distance_km(user: User, restaurant: Restaurant) -> float:
    return haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)


def dish_view(dish: Dish, user: User, restaurant: Restaurant, limits: Limits) -> DishView:
    reason = block_reason(dish, user.diet, user.allergens, limits)
    return DishView(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        rating=dish.rating,
        eta_minutes=eta_minutes(dish.prep_minutes, distance_km(user, restaurant)),
        orderable=reason is None,
        blocked_reason=reason,
    )
