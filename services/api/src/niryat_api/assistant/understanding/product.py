"""The words of a message that name the product."""

from __future__ import annotations

from collections.abc import Collection
from functools import cache

from tradecore.reference import data_dir, read_csv

from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.assistant.understanding.message import Message
from niryat_api.search.products import NOT_A_PRODUCT
from niryat_api.search.text import english_terms, stem, tokenize

#: Words in our product names that say nothing on their own: "leather" could be a bag, a shoe or a material.
_MODIFIERS = frozenset(
    map(
        stem,
        "cotton leather steel stainless wool silk jute plastic rubber wooden wood brass copper iron metal glass paper men women"
        " baby ladies printed knitted woven frozen fresh dried raw ground whole black green white red basic synthetic"
        " textile polyester viscose polyethylene cast light heavy round neck neckline sports kitchen household hand"
        " pack cut cutting polished stone cable fibre dress".split(),
    )
)
#: Words of our keywords that are about something else in most messages.
_NOISE = frozenset(
    map(
        stem,
        "bulk packet big general small articles article set home use top power ring free card truck highway off toe style"
        " ladies' s n e device network communication wire natural other others similar machine test vehicle' food"
        " animal feed holder oil' farm care air water' made hot cold".split(),
    )
) | {"t"}
_SELL: Lexicon[str] = Lexicon(
    {
        "sell": "sell, selling, export, exporting, ship, supply, make, manufacture, bechte, bechta, bechti, banate, banata, बेचते, बेचता,"
        " बेचती, बेचना, बनाते, बनाता, निर्यात, एक्सपोर्ट, भेजना, भेजते, bhejna, விற்*, ஏற்றுமதி, தயாரி*, அனுப்ப*"
    }
)

_PARTS: Lexicon[bool] = Lexicon({True: "part, spares, पार्ट, पार्ट्स, पुर्ज़ा, पुर्ज़े, பார்ட்ஸ், பாகம், உதிரிபாகம்"})


@cache
def _vocabulary() -> frozenset[str]:
    rows = read_csv(data_dir() / "knowledge" / "product_names.csv")
    words = {token for row in rows for token in tokenize(f"{row['name']} {row['name_hi']} {row['keywords']}")}
    return frozenset(words - NOT_A_PRODUCT - _NOISE)


def product_word(message: Message, index: int) -> str:
    """The English product word at a position, or nothing. Hindi names without a translation stay as they are."""
    word = message.word(index)
    if not word or not message.tokens[index].is_word:
        return ""
    if word.isascii():
        return word if stem(word) in _vocabulary() else ""
    if english := english_terms(stem(word)):
        return " ".join(term for term in english.split() if term in _vocabulary())
    return word if stem(word) in _vocabulary() else ""


def goods_at(message: Message, index: int) -> range:
    """The neighbouring words that name one product, such as "cashew nuts", or an empty range."""
    first = last = index
    if not product_word(message, index):
        return range(0)
    while product_word(message, first - 1):
        first -= 1
    while product_word(message, last + 1):
        last += 1
    return range(first, last + 1)


def product_name(message: Message, taken: Collection[int]) -> str:
    """The product in the user's words, in English as far as we know the words. ``taken`` words mean something else."""
    words: list[str] = []
    for index in range(len(message.tokens)):
        if index in taken or index in message.denied:
            continue
        if message.word(index) == "t" and message.word(index + 1):
            words.append("t")
        words += product_word(message, index).split()
        if words and _PARTS.at(message.tokens, index):
            words.append("parts")  # car parts are not cars
    unique = list(dict.fromkeys(words))
    telling = [word for word in unique if stem(word) not in _MODIFIERS and word != "t"]
    if not telling and not (unique and _SELL.find(message.tokens)):
        return ""
    return " ".join(unique).replace("t shirt", "t-shirt")[:200]
