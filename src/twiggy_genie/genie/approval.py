import re

_YES = {
    "yes", "y", "yeah", "yep", "yup", "yes yes", "yes please", "yes confirm", "confirm", "confirmed",
    "confirm order", "confirm the order", "place it", "place the order", "place order", "yes place it",
    "yes place the order", "yes order it", "order it", "go ahead", "yes go ahead", "do it", "yes do it",
    "haan", "ha", "haanji", "haan ji", "ji haan", "haan kar do", "kar do", "order kar do",
    "haan order kar do", "theek hai", "thik hai", "हाँ", "हां", "जी हाँ", "जी हां",
}  # fmt: skip

# only these may surround a yes; any other character may change its meaning, so it is not one
_IGNORED = re.compile("[\\s.,!'👍✅🙏🙂😊]+")


def is_approval(text: str) -> bool:
    return " ".join(_IGNORED.sub(" ", text.lower()).split()) in _YES
