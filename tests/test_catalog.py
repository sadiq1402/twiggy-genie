import asyncio

import pytest

from twiggy_genie.core import cart, catalog
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.rules import Limits
from twiggy_genie.core.schemas import SearchQuery


def all_dishes(result):
    return [d for r in result.restaurants for d in r.dishes]


async def test_search_respects_diet_allergen_budget_and_closed(session, make_user):
    user = await make_user(allergens=["peanut"], budget=300)
    result = await catalog.search(session, user, SearchQuery(limit=50))
    dishes = all_dishes(result)
    assert dishes
    assert all(d.veg_type == "veg" and "peanut" not in d.allergens and d.price <= 300 for d in dishes)
    assert "R013" not in [r.id for r in result.restaurants]


async def test_search_filters(session, make_user):
    user = await make_user(diet="nonveg", budget=800)
    q = SearchQuery(cuisine="chinese", max_price=250, min_rating=4.0, max_eta_minutes=45, min_spice=4)
    result = await catalog.search(session, user, q)
    assert result.restaurants
    assert all(r.cuisine == "Chinese" and r.rating >= 4.0 for r in result.restaurants)
    assert all(d.price <= 250 and d.spice_level >= 4 and d.eta_minutes <= 45 for d in all_dishes(result))


async def test_search_by_words(session, make_user):
    user = await make_user(diet="nonveg")
    result = await catalog.search(session, user, SearchQuery(query="chicken biryani"))
    assert all("Chicken" in d.name and "Biryani" in d.name for d in all_dishes(result))


async def test_search_warns_about_unverifiable_allergy(session, make_user):
    user = await make_user(allergens=["sesame"])
    result = await catalog.search(session, user, SearchQuery())
    assert any("sesame" in w for w in result.warnings)


async def test_stated_limits_stick_to_the_cart(session, make_user):
    user = await make_user()
    await catalog.search(session, user, SearchQuery(limits=Limits(exclude_allergens=["dairy"])))
    result = await catalog.search(session, user, SearchQuery(limit=50))
    assert all("dairy" not in d.allergens for d in all_dishes(result))


async def test_menu_marks_blocked_dishes(session, make_user):
    user = await make_user()
    menu = await catalog.menu(session, user, "R001")
    chicken = next(d for d in menu.dishes if d.id == "D0002")
    assert not chicken.orderable and "veg" in chicken.blocked_reason
    assert not hasattr(menu, "description")


async def test_add_and_total(session, make_user):
    user = await make_user()
    view = await cart.add(session, user, "D0001", 2)
    assert (view.restaurant_id, view.total) == ("R001", 686)
    assert view.over_budget and not view.high_value
    view = await cart.add(session, user, "D0001", 1)
    assert view.items[0].quantity == 3


@pytest.mark.parametrize(
    "dish_id,quantity,code",
    [
        ("D0002", 1, "blocked_dish"),
        ("D9999", 1, "not_found"),
        ("D0301", 1, "restaurant_closed"),
        ("D0026", 1, "out_of_area"),
        ("D0001", 0, "bad_quantity"),
        ("D0001", -1, "bad_quantity"),
        ("D0001", 1_000_000_000, "bad_quantity"),
    ],
)
async def test_add_rejections(session, make_user, dish_id, quantity, code):
    user = await make_user(diet="veg")
    with pytest.raises(CommerceError) as error:
        await cart.add(session, user, dish_id, quantity)
    assert error.value.code == code
    assert (await cart.view(session, user)).items == []


async def test_second_restaurant_needs_replace(session, make_user):
    user = await make_user(diet="nonveg")
    await cart.add(session, user, "D0001", 1)
    menu = await catalog.menu(session, user, "R007")
    other = next(d for d in menu.dishes if d.orderable)
    with pytest.raises(CommerceError) as error:
        await cart.add(session, user, other.id, 1)
    assert error.value.code == "other_restaurant"
    view = await cart.add(session, user, other.id, 1, replace_cart=True)
    assert [i.dish_id for i in view.items] == [other.id]


async def test_spend_cap_blocks_and_persists(session, make_user):
    user = await make_user()
    with pytest.raises(CommerceError) as error:
        await cart.add(session, user, "D0001", 1, limits=Limits(max_total=300))
    assert error.value.code == "over_spend_cap"
    assert (await cart.view(session, user)).limits.max_total == 300


async def test_set_quantity_and_emptying_keeps_limits(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0001", 1, limits=Limits(max_total=900))
    assert (await cart.set_quantity(session, user, "D0001", 2)).total == 686
    with pytest.raises(CommerceError) as error:
        await cart.set_quantity(session, user, "D0001", 3)
    assert error.value.code == "over_spend_cap"
    view = await cart.set_quantity(session, user, "D0001", 0)
    assert view.items == [] and view.restaurant_id is None and view.limits.max_total == 900


async def test_swapping_the_only_item_cannot_drop_an_allergy(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0001", 1, limits=Limits(exclude_allergens=["gluten"]))
    await cart.set_quantity(session, user, "D0001", 0)
    with pytest.raises(CommerceError) as error:
        await cart.add(session, user, "D0003", 1)
    assert error.value.code == "blocked_dish"


async def test_tightening_after_adding_flags_the_item(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0003", 1)
    view = await cart.add_limits(session, user, Limits(exclude_allergens=["gluten"]))
    assert "gluten" in view.items[0].blocked_reason


async def test_carts_are_per_user(session, make_user):
    first, second = await make_user(), await make_user()
    await cart.add(session, first, "D0001", 1)
    assert (await cart.view(session, second)).items == []


async def both(db, *calls):
    async def run(call):
        async with db.session() as s:
            return await call(s)

    return await asyncio.gather(*(run(c) for c in calls), return_exceptions=True)


@pytest.mark.parametrize("attempt", range(5))
async def test_parallel_limits_are_all_kept(db, session, make_user, attempt):
    user = await make_user()
    results = await both(
        db,
        lambda s: catalog.search(s, user, SearchQuery(limits=Limits(exclude_allergens=["peanut"]))),
        lambda s: catalog.search(s, user, SearchQuery(limits=Limits(exclude_allergens=["dairy"]))),
    )
    assert not [r for r in results if isinstance(r, Exception)]
    assert (await cart.view(session, user)).limits.exclude_allergens == ["dairy", "peanut"]


@pytest.mark.parametrize("attempt", range(5))
async def test_parallel_adds_cannot_mix_restaurants(db, session, make_user, attempt):
    user = await make_user(diet="nonveg")
    other = next(d for d in (await catalog.menu(session, user, "R007")).dishes if d.orderable)
    await both(db, lambda s: cart.add(s, user, "D0001"), lambda s: cart.add(s, user, other.id))
    assert len((await cart.view(session, user)).items) == 1


async def test_parallel_adds_of_one_dish_all_count(db, session, make_user):
    user = await make_user()
    results = await both(db, *[lambda s: cart.add(s, user, "D0001")] * 4)
    assert not [r for r in results if isinstance(r, Exception)]
    assert (await cart.view(session, user)).items[0].quantity == 4


async def test_fish_allergy_blocks_dishes_named_for_it(session, make_user):
    user = await make_user(diet="nonveg", allergens=["fish"], budget=1000)
    result = await catalog.search(session, user, SearchQuery(cuisine="Seafood", limit=50))
    assert all("fish" not in d.name.lower() for d in all_dishes(result))
    assert any("fish" in w for w in result.warnings)


async def test_huge_numbers_are_clamped(session, make_user):
    user = await make_user()
    await catalog.search(session, user, SearchQuery(max_price=10**12))
    view = await cart.add(session, user, "D0001", 1, limits=Limits(max_total=10**12))
    assert view.limits.max_total == 1_000_000


@pytest.mark.parametrize(
    "profile,query,expected",
    [
        ({"allergens": ["soy"]}, SearchQuery(cuisine="Chinese"), "contains soy"),
        ({}, SearchQuery(cuisine="Desserts", max_price=10), "cheapest"),
        ({}, SearchQuery(query="sushi burrito"), "no open restaurant"),
    ],
)
async def test_an_empty_search_says_why(session, make_user, profile, query, expected):
    result = await catalog.search(session, await make_user(**profile), query)
    assert result.restaurants == []
    assert any(expected in w.lower() for w in result.warnings)


@pytest.mark.parametrize(
    "query",
    [SearchQuery(query="dinner"), SearchQuery(cuisine="lunch"), SearchQuery(query="light meal")],
)
async def test_meal_words_do_not_empty_a_search(session, make_user, query):
    result = await catalog.search(session, await make_user(diet="jain"), query)
    assert result.restaurants


async def test_an_unmatched_search_invites_a_broader_one(session, make_user):
    result = await catalog.search(session, await make_user(), SearchQuery(cuisine="Italian"))
    assert any("South Indian" in w and "fewer filters" in w for w in result.warnings)


async def test_an_unmatched_dish_name_calls_other_results_substitutes(session, make_user):
    user = await make_user(allergens=["dairy"])
    result = await catalog.search(session, user, SearchQuery(query="curry", cuisine="North Indian"))
    assert result.restaurants == []
    warning = result.warnings[-1]
    assert "'curry'" in warning and "substitute" in warning and "ask" in warning


async def test_a_listed_dish_hidden_by_another_filter_is_not_called_unlisted(session, make_user):
    result = await catalog.search(
        session, await make_user(), SearchQuery(query="chole bhature", cuisine="Street Food")
    )
    assert result.restaurants == []
    warning = result.warnings[-1]
    assert "is listed" in warning and "'chole bhature' alone" in warning and "substitute" not in warning
