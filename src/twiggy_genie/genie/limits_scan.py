import re

from twiggy_genie.core.rules import Limits, normalize_allergens

_WORD = (
    r"(?:tree[\s-]?nuts?|peanuts?|groundnuts?|nuts?|cashews?|almonds?|walnuts?|pistachios?|dairy|lactose|"
    r"milk|gluten|wheat|soy(?:a|bean)?|eggs?|shellfish|seafood|prawns?|shrimps?|crabs?)\b"
)
_LIST = rf"{_WORD}(?:\s*(?:,|/|\band\b|\bor\b)\s*{_WORD})*"
_NEGATED = re.compile(
    rf"\b(?:no|without|avoid|(?<!not )allergic to|allergy to|can'?t (?:eat|have)|cannot (?:eat|have)|"
    rf"don'?t eat|hold the|bina)\s+(?:any\s+)?({_LIST})"
)
_SUFFIXED = re.compile(rf"\b({_WORD})(?:[\s-]free\b|\s+allerg(?:y|ic)\b|\s+(?:nahi|nahin|mat)\b)")
# an allergen we have no data for is still passed on, so the user is told it cannot be checked
_UNKNOWN = re.compile(r"\b(?:(?<!not )allergic to|allergy to)\s+([a-z]+)|\b([a-z]+)\s+allergy\b")
_DIETS = (
    ("veg", r"(?<!non )(?<!non-)(?<!not )\bvegetarian\b|\bpure veg\b|\bveg only\b|\bonly veg\b|"
            r"\bi(?: a|')?m (?:a )?veg\b|\bvegan\b"),
    ("jain", r"(?<!not )\bjain\b"),
    ("eggetarian", r"\beggetarian\b"),
)  # fmt: skip
_NOT_MONEY = r"(?!\d|\s*(?:min|km|calorie|kcal|g\b))"
_CAPS = (
    re.compile(
        r"\b(?:under|below|within|less than|max(?:imum)?(?: of)?|budget(?: of| is)?|upto|up to)\s*"
        rf"(?:₹|rs\.?|inr)?\s*(\d{{2,6}}){_NOT_MONEY}"
    ),
    re.compile(r"(?:₹|rs\.?)?\s*\b(\d{2,6})\s*(?:rupees?\s*)?(?:se kam|ke andar|tak)\b"),
)
_NOT_ALLERGENS = {"a", "an", "the", "any", "my", "food", "have", "got"}


def scan_limits(text: str) -> Limits:
    text = text.lower().replace("’", "'")
    allergens = [w for m in _NEGATED.finditer(text) for w in re.findall(_WORD, m.group(1))]
    allergens += [m.group(1) for m in _SUFFIXED.finditer(text)]
    for match in _UNKNOWN.finditer(text):
        word = match.group(1) or match.group(2)
        if word not in _NOT_ALLERGENS and not re.fullmatch(_WORD, word) and word != "tree":
            allergens.append(word)
    diets = [diet for diet, pattern in _DIETS if re.search(pattern, text)]
    if "vegan" in text:
        allergens += ["dairy", "egg"]
    caps = [int(m.group(1)) for pattern in _CAPS for m in pattern.finditer(text)]
    known, unknown = normalize_allergens(allergens)
    return Limits(
        diets=diets, exclude_allergens=sorted(known | unknown), max_total=min(caps) if caps else None
    )
