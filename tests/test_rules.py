from datetime import datetime

import pytest

from twiggy_genie.core.clock import IST, now_ist
from twiggy_genie.core.geo import LOCALITIES, eta_minutes, haversine_km
from twiggy_genie.core.rules import Limits, block_reason, is_open, normalize_allergens
from twiggy_genie.db import Dish, Restaurant


def dish(veg_type="veg", jain=False, allergens=()):
    return Dish(id="D", name="x", veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


@pytest.mark.parametrize(
    "diet,veg_type,jain,allowed",
    [
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("nonveg", "nonveg", False, True),
    ],
)
def test_diet(diet, veg_type, jain, allowed):
    assert (block_reason(dish(veg_type, jain), diet, [], Limits()) is None) is allowed


@pytest.mark.parametrize(
    "said,known",
    [
        ("Peanuts", {"peanut"}),
        ("nuts", {"peanut", "tree_nut"}),
        ("Tree Nuts", {"tree_nut"}),
        ("lactose", {"dairy"}),
        ("milk", {"dairy"}),
        ("wheat", {"gluten"}),
        ("prawns", {"shellfish"}),
        ("Eggs", {"egg"}),
        ("soya", {"soy"}),
    ],
)
def test_allergen_synonyms(said, known):
    assert normalize_allergens([said]) == (known, set())


def test_unknown_allergen_is_unverifiable():
    assert normalize_allergens(["sesame", "dairy"]) == ({"dairy"}, {"sesame"})


def test_profile_allergen_blocks_even_when_misspelled():
    assert "peanut" in block_reason(dish(allergens=["peanut"]), "veg", ["Peanuts"], Limits())


def test_stated_limits_block():
    assert block_reason(dish(allergens=["soy"]), "veg", [], Limits(exclude_allergens=["soya"]))
    assert block_reason(dish("egg"), "nonveg", [], Limits(diets=["veg"]))


def test_tighten_never_loosens():
    strict = Limits(diets=["veg"], exclude_allergens=["peanut"], max_total=300)
    result = strict.tighten(Limits(diets=["nonveg"], exclude_allergens=["soy"], max_total=900))
    assert result.max_total == 300
    assert result.exclude_allergens == ["peanut", "soy"]
    assert block_reason(dish("nonveg"), "nonveg", [], result)


def test_both_stated_diets_apply():
    result = Limits(diets=["eggetarian"]).tighten(Limits(diets=["jain"]))
    assert block_reason(dish("egg"), "nonveg", [], result)
    assert block_reason(dish("veg", jain=False), "nonveg", [], result)


@pytest.mark.parametrize(
    "hours,flag,clock,expected",
    [
        ("10:00-23:00", True, "12:00", True),
        ("10:00-23:00", True, "09:59", False),
        ("10:00-23:00", True, "23:00", False),
        ("18:00-02:00", True, "01:00", True),
        ("18:00-02:00", True, "03:00", False),
        ("10:00-23:00", False, "12:00", False),
    ],
)
def test_opening(hours, flag, clock, expected):
    hour, minute = map(int, clock.split(":"))
    now = datetime(2026, 12, 26, hour, minute, tzinfo=IST)
    assert is_open(Restaurant(is_open=flag, open_hours=hours), now) is expected


def test_clock_override():
    assert (now_ist("13:05").hour, now_ist("13:05").minute) == (13, 5)


def test_eta_adds_travel_at_20_kmph_rounded_up():
    assert eta_minutes(10, 5.0) == 25
    assert eta_minutes(10, 0.1) == 11


def test_localities_are_inside_their_city():
    centres = {
        "Bengaluru": (12.968, 77.587),
        "Mumbai": (19.059, 72.878),
        "Delhi": (28.6225, 77.2146),
        "Hyderabad": (17.389, 78.480),
        "Chennai": (13.069, 80.275),
        "Pune": (18.512, 73.875),
    }
    assert set(LOCALITIES) == set(centres)
    for city, places in LOCALITIES.items():
        assert places
        for lat, lng in places.values():
            assert haversine_km(lat, lng, *centres[city]) < 15
