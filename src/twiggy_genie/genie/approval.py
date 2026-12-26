import re

_YES = {
    "yes", "y", "yeah", "yep", "yes please", "yes confirm", "confirm", "confirmed", "confirm order",
    "place it", "place the order", "place order", "yes place it", "yes place the order", "order it",
    "go ahead", "yes go ahead", "do it", "yes do it",
    "haan", "ha", "haanji", "haan ji", "ji haan", "haan kar do", "kar do", "order kar do",
    "theek hai", "thik hai",
}  # fmt: skip


def is_approval(text: str) -> bool:
    words = re.sub(r"[^a-z\s]", " ", text.lower()).split()
    # a question or a number means the user is still deciding or changing something
    if "?" in text or any(c.isdigit() for c in text):
        return False
    return " ".join(words) in _YES
