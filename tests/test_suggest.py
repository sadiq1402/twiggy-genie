import pytest

from twiggy_genie.core import cart, suggest
from twiggy_genie.core.clock import now_ist
from twiggy_genie.core.rules import Limits
from twiggy_genie.db import Dish


@pytest.mark.parametrize(
    "hour,label",
    [
        (4, "Late night"),
        (5, "Breakfast time"),
        (11, "Lunch time"),
        (16, "Snack time"),
        (19, "Dinner time"),
        (23, "Late night"),
    ],
)
def test_the_hour_picks_the_meal(hour, label):
    assert suggest.meal(hour)[0] == label


async def test_suggestions_suit_the_time_and_the_user(session, make_user):
    user = await make_user(allergens=["dairy"], budget=400)
    found = await suggest.suggestions(session, user, now_ist("13:00"))
    assert found.label == "Lunch time"
    assert 0 < len(found.dishes) <= 3
    for hit in found.dishes:
        dish = await session.get(Dish, hit.dish_id)
        assert dish.name.split(" (")[0] in suggest.meal(13)[1]
        assert dish.veg_type == "veg" and "dairy" not in dish.allergens and dish.price <= 400
    assert len({d.name.split(" (")[0] for d in found.dishes}) == len(found.dishes)
    assert len({d.restaurant_name for d in found.dishes}) == len(found.dishes)


async def test_nothing_is_suggested_when_kitchens_are_shut(session, make_user):
    found = await suggest.suggestions(session, await make_user(), now_ist("03:00"))
    assert found.dishes == []


async def test_suggestions_keep_limits_stated_in_the_chat(session, make_user):
    user = await make_user(diet="nonveg")
    await cart.add_limits(session, user, Limits(diets=["veg"], max_total=250))
    found = await suggest.suggestions(session, user, now_ist("13:00"))
    assert found.dishes
    for hit in found.dishes:
        assert (await session.get(Dish, hit.dish_id)).veg_type == "veg" and hit.price <= 250


async def test_suggestions_warn_about_an_allergy_the_data_cannot_check(session, make_user):
    user = await make_user(allergens=["sesame"])
    found = await suggest.suggestions(session, user, now_ist("13:00"))
    assert any("sesame" in w for w in found.warnings)
