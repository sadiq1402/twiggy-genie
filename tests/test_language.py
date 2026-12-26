import json
from pathlib import Path

import pytest

from twiggy_genie.genie.language import is_hinglish


@pytest.mark.parametrize(
    "text",
    [
        "isko kam spicy wali kisi cheez se badal do",
        "kuch spicy chahiye 300 ke andar",
        "mujhe peanuts se allergy hai",
        "Mera usual mangwa do",
        "haan",
        "do plate biryani bhej do bhai",
        "कुछ तीखा चाहिए",
    ],
)
def test_hinglish_is_recognised(text):
    assert is_hinglish(text)


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "make it two",
        "do you have a masala dosa?",
        "hi, the main course for me please",
        "Kadai Paneer and Chole Bhature",
        "swap the paneer for something less spicy",
    ],
)
def test_english_is_left_alone(text):
    assert not is_hinglish(text)


def test_no_sample_intent_reads_as_hinglish():
    intents = json.loads((Path(__file__).parents[1] / "data" / "intents.json").read_text())
    assert [i["text"] for i in intents if is_hinglish(i["text"])] == []
