import pytest

from twiggy_genie.core.rules import Limits
from twiggy_genie.genie.approval import is_approval
from twiggy_genie.genie.limits_scan import scan_limits


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "Yes.",
        "yes please",
        "CONFIRM",
        "haan",
        "haan kar do",
        "place it",
        "go ahead!",
        "Yes, place the order",
    ],
)
def test_approval(text):
    assert is_approval(text)


@pytest.mark.parametrize(
    "text",
    [
        "yes but make it two",
        "no",
        "not yet",
        "ok what's in it?",
        "yesterday",
        "don't place it",
        "yes?  wait",
        "sure thing but swap the dosa",
        "",
    ],
)
def test_not_approval(text):
    assert not is_approval(text)


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
            Limits(diets=["veg"], exclude_allergens=["peanut"], max_total=300),
        ),
        (
            "a vegetarian dinner without dairy under ₹350",
            Limits(diets=["veg"], exclude_allergens=["dairy"], max_total=350),
        ),
        ("jain food, gluten free", Limits(diets=["jain"], exclude_allergens=["gluten"])),
        ("chinese food, I am allergic to soy", Limits(exclude_allergens=["soy"])),
        ("no nuts or eggs please", Limits(exclude_allergens=["egg", "peanut", "tree_nut"])),
        ("I have a sesame allergy", Limits(exclude_allergens=["sesame"])),
        ("I'm allergic to mushrooms", Limits(exclude_allergens=["mushrooms"])),
        ("peanut nahi chahiye, 300 ke andar", Limits(exclude_allergens=["peanut"], max_total=300)),
        ("something within Rs. 450", Limits(max_total=450)),
    ],
)
def test_scan(text, expected):
    assert scan_limits(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "I want prawn curry",
        "egg fried rice please",
        "within 30 minutes",
        "under 30 mins",
        "non veg biryani for two",
        "veg hakka noodles",
        "no problem, go on",
        "I'm not allergic to peanuts",
        "make it two",
    ],
)
def test_scan_leaves_ordinary_requests_alone(text):
    assert scan_limits(text) == Limits()
