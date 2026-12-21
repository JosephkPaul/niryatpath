"""Turning text into search terms, for English, Hindi and the way people type product names."""

from __future__ import annotations

import re

#: ``\w`` alone would split Hindi words at vowel signs, so the Devanagari block is listed too.
_TOKEN = re.compile(r"[\w\u0900-\u097F]+")

_STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "me",
        "must",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
        "का",
        "की",
        "के",
        "को",
        "में",
        "से",
        "है",
        "हैं",
        "और",
        "या",
        "क्या",
        "कैसे",
        "मेरा",
        "मेरी",
        "मेरे",
        "पर",
    ]
)

#: Question words in Hindi, so that search over the English notes also works without a language model.
HINDI_TERMS = {
    "शुल्क": "duty tariff",
    "टैरिफ": "duty tariff",
    "कर": "duty",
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
    "समझौते": "agreement",
    "कपड़ा": "fabric textile",
    "कपड़े": "clothing textile",
    "चमड़ा": "leather",
    "चमड़े": "leather",
    "झींगा": "shrimp",
    "झींगे": "shrimp",
    "मसाले": "spices",
    "चाय": "tea",
    "कोटा": "quota",
    "प्रमाण": "proof statement origin",
    "पैकेजिंग": "packaging",
    "लेबल": "label",
    "कार्बन": "carbon cbam",
    "इस्पात": "steel",
    "छोटे": "small",
}


def _stem(token: str) -> str:
    """Enough English stemming to match "duties" with "duty" and "shirts" with "shirt"."""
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
        tokens.append(_stem(raw))
        if raw in HINDI_TERMS:
            tokens.extend(HINDI_TERMS[raw].split())
    return tokens
