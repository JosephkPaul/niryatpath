"""Turning text into search terms, for English, Hindi and the way people type product names."""

from __future__ import annotations

import re
from collections.abc import Mapping

#: ``\w`` alone would split Hindi words at vowel signs, so the Devanagari block is listed too.
_TOKEN = re.compile(r"[\w\u0900-\u097F]+")

_STOP_WORDS = frozenset(
    "a an and are as at be by can do does for from has have how i if in into is it its may me"
    " must my no not of on or our so than that the their them there these they this to was we"
    " what when where which who why will with you your का की के को में से है हैं और या क्या कैसे"
    " मेरा मेरी मेरे पर मैं हम हमारा हमारे लिए कौन सा सी कर करना करते करें सकता सकते हूँ हूं चाहिए".split()
)

#: "चीनी" (sugar) would become "चीन" (China).
_KEEP = frozenset({"चीनी"})
_HINDI_ENDINGS = ("ियों", "ियाँ", "ियां", "ाओं", "ाएँ", "ाएं", "ुओं", "ों", "ें", "ो", "े", "ी", "ा", "ि")


def _stem_hindi(token: str) -> str:
    """Hindi nouns change their ending: खिलौना, खिलौने and खिलौनों are all "toy"."""
    if token in _KEEP:
        return token
    ending = next((e for e in _HINDI_ENDINGS if token.endswith(e) and len(token) - len(e) >= 2), "")
    return token.removesuffix(ending)


#: Trade words in Hindi, so that search over the English notes also works without a language model.
HINDI_TERMS = {
    _stem_hindi(hindi): english
    for hindi, english in {
        "शुल्क": "duty tariff",
        "टैरिफ": "duty tariff",
        "ड्यूटी": "duty",
        "बचत": "saving",
        "मूल": "origin",
        "नियम": "rule",
        "दस्तावेज़": "document",
        "दस्तावेज": "document",
        "निर्यात": "export",
        "आयात": "import",
        "यूरोप": "eu",
        "कब": "when start",
        "लागू": "force start",
        "समझौता": "agreement",
        "कपड़ा": "fabric textile",
        "धागा": "yarn",
        "चमड़ा": "leather",
        "बैग": "bag",
        "जूता": "shoe footwear",
        "गहना": "jewellery",
        "सोना": "gold",
        "दवा": "medicine",
        "दवाई": "medicine",
        "चावल": "rice",
        "चीनी": "sugar",
        "चीन": "china chinese",
        "कालीन": "carpet",
        "झींगा": "shrimp",
        "मछली": "fish",
        "मसाला": "spices",
        "हल्दी": "turmeric",
        "चाय": "tea",
        "शराब": "wine spirits",
        "खिलौना": "toy",
        "मशीन": "machinery",
        "फर्नीचर": "furniture",
        "कोटा": "quota",
        "प्रमाण": "proof statement origin",
        "प्रमाणपत्र": "certificate requirement",
        "जाँच": "test check",
        "जांच": "test check",
        "पैकेजिंग": "packaging",
        "लेबल": "label",
        "कार्बन": "carbon cbam",
        "इस्पात": "steel",
        "स्टील": "steel",
        "जंगल": "deforestation",
        "छोटा": "small",
        "बाज़ार": "market",
        "बाजार": "market",
        "प्रतिस्पर्धी": "competitor",
        "हस्ताक्षर": "sign",
        "रिकॉर्ड": "record",
        "वापस": "refund back",
    }.items()
}


def _stem(token: str) -> str:
    """Enough stemming to match "duties" with "duty" and "shirts" with "shirt"."""
    if not token.isascii():
        return _stem_hindi(token)
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith(("sses", "shes", "ches", "xes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    tokens = []
    for raw in _TOKEN.findall(text.lower()):
        if raw in _STOP_WORDS:
            continue
        tokens.append(token := _stem(raw))
        if token in HINDI_TERMS:
            tokens.extend(HINDI_TERMS[token].split())
    return tokens


def replace_words(text: str, replacements: Mapping[str, str]) -> str:
    """Exchange words by their stem and leave the rest of the text as it is."""
    if not replacements:
        return text
    return _TOKEN.sub(lambda match: replacements.get(_stem(match[0].lower()), match[0]), text)


def english_keywords(text: str) -> str:
    """The notes are in English. For a Hindi question, search with the English words we know for its terms."""
    if not re.search(r"[\u0900-\u097F]", text):
        return text
    words = dict.fromkeys(token for token in tokenize(text) if token.isascii())
    return " ".join(words) or text
