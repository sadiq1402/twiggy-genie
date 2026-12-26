import pytest

from twiggy_genie.core.rules import Limits, normalize_allergens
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


@pytest.mark.parametrize(
    "text,allergens",
    [
        ("mujhe peanuts se allergy hai", ["peanut"]),
        ("mujhe gluten se allergy hai, upma do", ["gluten"]),
        ("I'm allergic to all nuts", ["peanut", "tree_nut"]),
        ("I'm lactose intolerant", ["dairy"]),
        ("eggless brownie please", ["egg"]),
        ("I don't want peanuts", ["peanut"]),
        ("I do not eat eggs", ["egg"]),
        ("anda nahi chahiye", ["egg"]),
        ("bina ande ke", ["egg"]),
        ("doodh nahi", ["dairy"]),
        ("moongfali nahi", ["peanut"]),
        ("allergic to peanuts and sesame", ["peanut", "sesame"]),
    ],
)
def test_scan_allergy_phrasings(text, allergens):
    assert scan_limits(text).exclude_allergens == allergens


@pytest.mark.parametrize(
    "name,known",
    [
        ("kaju", "tree_nut"),
        ("moongfali", "peanut"),
        ("paneer", "dairy"),
        ("ghee", "dairy"),
        ("curd", "dairy"),
        ("lobster", "shellfish"),
        ("tofu", "soy"),
        ("maida", "gluten"),
        ("peanut butter", "peanut"),
        ("dairy products", "dairy"),
        ("nut allergy", "peanut"),
    ],
)
def test_ingredient_names_block(name, known):
    assert known in normalize_allergens([name])[0]


@pytest.mark.parametrize(
    "text,cap",
    [
        ("within 30-40 minutes", None),
        ("within 30 to 40 mins", None),
        ("food for up to 10 people", None),
        ("4 biryanis under 300 each", None),
        ("under 12,000", 12000),
        ("under 1,500", 1500),
        ("under ₹1,000", 1000),
        ("under 2k", 2000),
        ("300 rupaye ke andar", 300),
        ("300 rs se kam", 300),
        ("biryani, 300 max", 300),
        ("not more than 300", 300),
    ],
)
def test_scan_caps(text, cap):
    assert scan_limits(text).max_total == cap


@pytest.mark.parametrize(
    "text",
    [
        "I'm not a vegetarian, get me chicken",
        "not vegan",
        "is it vegan?",
        "I don't have a peanut allergy",
        "I have no nut allergy",
    ],
)
def test_scan_respects_negations_and_questions(text):
    assert scan_limits(text) == Limits()


@pytest.mark.parametrize("text", ["yes, लेकिन एक और डोसा", "yes, रुको", "haan मत करो", "yes ❌"])
def test_other_scripts_and_symbols_are_not_approval(text):
    assert not is_approval(text)


@pytest.mark.parametrize(
    "text",
    ["हाँ", "जी हाँ", "yes yes", "yup", "haan order kar do", "yes order it", "confirm the order", "yes 👍"],
)
def test_more_ways_to_say_yes(text):
    assert is_approval(text)
