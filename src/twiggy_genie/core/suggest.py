from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.core import cart
from twiggy_genie.core.common import allergy_warnings, dish_view
from twiggy_genie.core.rules import is_open
from twiggy_genie.core.schemas import Suggestion, Suggestions
from twiggy_genie.db import Dish, Restaurant, User

SHOWN = 3

# what usually gets eaten in India at each time of day: first hour, label, dish names
MEALS = (
    (5, "Breakfast time", ("Masala Dosa", "Idli Sambar", "Medu Vada", "Rava Upma", "Aloo Paratha")),
    (
        11,
        "Lunch time",
        (
            "Veg Thali",
            "Veg Dum Biryani",
            "Dal Makhani",
            "Hyderabadi Chicken Biryani",
            "Egg Biryani",
            "Lemon Rice",
            "Jeera Rice",
            "Chole Bhature",
        ),
    ),
    (
        16,
        "Snack time",
        ("Pav Bhaji", "Vada Pav", "Pani Puri", "Bhel Puri", "Dabeli", "Sprouts Chaat", "Chicken Kathi Roll"),
    ),
    (
        19,
        "Dinner time",
        (
            "Paneer Butter Masala",
            "Kadai Paneer",
            "Dal Makhani",
            "Millet Khichdi",
            "Veg Hakka Noodles",
            "Butter Chicken",
            "Rogan Josh",
            "Chole Bhature",
        ),
    ),
    (
        23,
        "Late night",
        ("Gulab Jamun", "Chocolate Brownie", "Fruit Custard", "Veg Hakka Noodles", "Egg Fried Rice"),
    ),
)


def meal(hour: int) -> tuple[str, tuple[str, ...]]:
    # before the first start hour it is still the previous night
    started = [entry for entry in MEALS if entry[0] <= hour] or MEALS
    _, label, names = started[-1]
    return label, names


async def suggestions(s: AsyncSession, user: User, now: datetime) -> Suggestions:
    limits = (await cart.view(s, user)).limits
    cap = limits.max_total or user.budget
    label, names = meal(now.hour)
    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.city == user.city, Dish.price <= cap)
    )
    found: list[tuple[tuple, str, Suggestion]] = []
    for dish, restaurant in (await s.execute(stmt)).all():
        kind = dish.name.split(" (")[0]
        if kind not in names or not is_open(restaurant, now):
            continue
        view = dish_view(dish, user, restaurant, limits)
        if not view.orderable:
            continue
        hit = Suggestion(
            dish_id=dish.id,
            name=dish.name,
            restaurant_name=restaurant.name,
            price=dish.price,
            eta_minutes=view.eta_minutes,
        )
        # the same order search uses, so the agent finds a tapped suggestion
        rank = (-view.rating, -restaurant.rating, view.eta_minutes, restaurant.id)
        found.append((rank, kind, hit))

    shown: list[Suggestion] = []
    kinds: set[str] = set()
    # best rated first, never the same dish or restaurant twice
    for _, kind, hit in sorted(found, key=lambda f: (f[0], f[2].dish_id)):
        if kind in kinds or any(hit.restaurant_name == other.restaurant_name for other in shown):
            continue
        kinds.add(kind)
        shown.append(hit)
    return Suggestions(label=label, dishes=shown[:SHOWN], warnings=allergy_warnings(user, limits))
