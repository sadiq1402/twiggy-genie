import re

from twiggy_genie.core.rules import Limits, normalize_allergens

# allergens and the words used for them; dish names such as paneer are left out, since "no paneer" is a taste
_WORD = (
    r"(?:tree[\s-]?nuts?|peanut butter|peanuts?|groundnuts?|nuts?|cashews?|almonds?|walnuts?|pistachios?|"
    r"dairy|lactose|milk|gluten|wheat|soy(?:a|bean)?|eggs?|shellfish|seafood|prawns?|shrimps?|crabs?|"
    r"anda|ande|doodh|moongfali|mungfali|kaju|badam)\b"
)
_LIST = rf"{_WORD}(?:\s*(?:,|/|&|\band\b|\bor\b)\s*{_WORD})*"
_FILLER = r"(?:(?:any|all|the|a|an)\s+)?"
_NEGATED = re.compile(
    rf"\b(?:no|without|avoid|(?<!not )allergic to|allergy to|can'?t (?:eat|have)|cannot (?:eat|have)|"
    rf"(?:don'?t|do not) (?:eat|want|add)|hold the|bina)\s+{_FILLER}({_LIST})"
)
_SUFFIXED = re.compile(
    rf"\b({_WORD})(?:[\s-]free\b|less\b|\s+allerg(?:y|ic)\b|\s+intoleran\w+|\s+(?:nahi|nahin|mat)\b)"
)
_GLUED = re.compile(r"\b(egg|dairy|nut|gluten)less\b")
# an allergen we have no data for is still passed on, so the user is told it cannot be checked
_NOT_ALLERGENS = {
    "a", "an", "the", "any", "all", "my", "food", "have", "got", "no", "se", "ki", "mujhe", "some", "severe",
    "serious", "bad", "this", "that", "of", "has",
}  # fmt: skip
_NAMED = (
    re.compile(rf"(?<!not )\b(?:allergic to|allergy to)\s+{_FILLER}([a-z]+)"),
    re.compile(r"\b([a-z]+)\s+(?:se\s+)?allergy\b"),
    # further items of a list, only where the clause clearly ends after them
    re.compile(r"(?<!not )\ballerg\w+ (?:to )?[a-z ]+?(?:,|\band\b|\bor\b)\s*([a-z]+)(?=\s*(?:$|[.,!;?]))"),
)
_DENIED = re.compile(
    r"\b(?:don'?t have|do not have|have no|no|not|without)\s+(?:a |an |any )?(?:[a-z-]+\s+){0,1}allerg\w*"
    r"|\b(?:not|isn'?t|am not)\s+(?:a |an )?(?:vegetarian|veg|vegan|jain|eggetarian)\b"
)
_QUESTION = re.compile(r"(?:^|[.!;])\s*(?:is|are|does|kya)\b[^.!?;]*\?")
_DIETS = (
    ("veg", r"(?<!non )(?<!non-)\bvegetarian\b|\bpure veg\b|\bveg only\b|\bonly veg\b|"
            r"\bi(?: a|')?m (?:a )?veg\b|\bvegan\b"),
    ("jain", r"\bjain\b"),
    ("eggetarian", r"\beggetarian\b"),
)  # fmt: skip
_NOT_MONEY = (
    r"(?!\d|\s*(?:-|to)\s*\d|\s*(?:min|km|calorie|kcal|g\b|people|persons?|pax|pieces?|pcs|plates?|items?)|"
    r"\s*(?:rupees?|rs\.?)?\s*(?:each|per\b|a piece|apiece))"
)
_AMOUNT = r"(?:₹|rs\.?|inr)?\s*(\d{2,7})"
_CAPS = (
    re.compile(
        r"\b(?:under|below|within|less than|not more than|no more than|max(?:imum)?(?: of)?|"
        rf"budget(?: of| is)?|upto|up to)\s*{_AMOUNT}{_NOT_MONEY}"
    ),
    re.compile(rf"{_AMOUNT}\s*(?:rupees?|rupaye|rupay|rs\.?|₹)?\s*(?:se kam|ke andar|tak|max)\b"),
)


def _amounts(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)
    return re.sub(r"\b(\d+(?:\.\d+)?)\s?k\b", lambda m: str(int(float(m.group(1)) * 1000)), text)


def scan_limits(text: str) -> Limits:
    text = _DENIED.sub(" ", _amounts(text.lower().replace("’", "'")))
    allergens = [w for m in _NEGATED.finditer(text) for w in re.findall(_WORD, m.group(1))]
    allergens += [m.group(1) for pattern in (_SUFFIXED, _GLUED) for m in pattern.finditer(text)]
    for pattern in _NAMED:
        for match in pattern.finditer(text):
            word = match.group(1)
            if word not in _NOT_ALLERGENS and word != "tree":
                allergens.append(word)
    statements = _QUESTION.sub(" ", text)
    diets = [diet for diet, pattern in _DIETS if re.search(pattern, statements)]
    if re.search(r"\bvegan\b", statements):
        allergens += ["dairy", "egg"]
    caps = [int(m.group(1)) for pattern in _CAPS for m in pattern.finditer(text)]
    known, unknown = normalize_allergens(allergens)
    return Limits(
        diets=diets, exclude_allergens=sorted(known | unknown), max_total=min(caps) if caps else None
    )
