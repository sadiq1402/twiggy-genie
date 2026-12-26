import re

# words that do not occur in English food orders, so one is enough
_HINDI = set(
    "hai hain haan nahi nahin chahiye mujhe mujhko humko mera meri kuch kya kitna kitne karo kardo karna "
    "wala wali wale isko usko ise isme badal cheez thoda zyada jyada kam ka ke ki bhai yaar aur andar bhej "
    "bhejo mangwa mangao manga dedo dijiye kijiye chalega theek thik accha acha sasta teekha tikha khana "
    "bhook bina wahi yeh".split()
)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def is_hinglish(text: str) -> bool:
    return bool(_DEVANAGARI.search(text)) or not _HINDI.isdisjoint(re.findall(r"[a-z]+", text.lower()))
