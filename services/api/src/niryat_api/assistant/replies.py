"""Understands a short reply to the question that is open: "yes", "nahi", "தெரியாது", "the leather ones", "INV-7".

A tap sends exact facts. Whoever speaks or types should get the same result, so a reply is matched with the choices of
the question before anything else reads it. What is not clearly one of them is left to the planner.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from niryat_api.assistant.case import Case, CaseFacts, Choice, NextQuestion
from niryat_api.assistant.understanding import amounts
from niryat_api.assistant.understanding.facts import Reader
from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.places import CITIES, INDIA
from niryat_api.assistant.understanding.sourcing import origin_of
from niryat_api.assistant.understanding.tokens import normalise
from niryat_api.assistant.understanding.topics import wants_to_import
from niryat_api.search.text import tokenize

_SHORT = 8

_ANSWER: Lexicon[str] = Lexicon(
    {
        "unsure": "do not know, not sure, no idea, not certain, unsure, can not say, cannot say, pata nahi, pata nahin, nahi pata,"
        " maloom nahi, malum nahi, nahi maloom, पता नहीं, नहीं पता, मालूम नहीं, नहीं मालूम, पक्का नहीं, theriyathu, theriyaathu,"
        " theriyadhu, theriyaadhu, theriyala, theriyale, தெரியாது, தெரியல, தெரியலை, தெரியலங்க, தெரியவில்லை, உறுதியாக தெரியவில்லை",
        "yes": "yes, yeah, yep, yup, sure, correct, of course, haan, han, haa, haanji, hanji, ji, हाँ, हां, जी, बिल्कुल, aam, aama,"
        " aamaa, aamam, ஆம், ஆமா, ஆமாம், ஆமாங்க",
        "no": "no, nope, nah, nahi, nahin, nai, nhi, नहीं, नही, जी नहीं, illai, illa, ille, illaiye, இல்லை, இல்ல, இல்லீங்க, இல்லைங்க,"
        " கிடையாது",
        "stop": "cancel, stop, later, not now, skip, forget it, रद्द, रहने दो, बाद में, baad mein, rehne do, ரத்து, வேண்டாம், பிறகு,"
        " அப்புறம், venda, vendam",
    }
)
_POLITE = frozenset(
    "please sir madam ok okay thanks thank you good fine great hello hi hey namaste namaskar vanakkam theek thik hai achha accha"
    " sar सर मैडम जी धन्यवाद शुक्रिया ठीक है अच्छा नमस्ते नमस्कार हैलो நன்றி சார் மேடம் சரி வணக்கம் ஹலோ".split()
)
#: Words that ask, for speech and for people who leave out the question mark.
_ASKS: Lexicon[str] = Lexicon(
    {
        "asks": "what, which, how, when, why, who, where, explain, tell me, describe, show me, kitna, kitni, kitne, kaise, kab, kaun, kya, kyon, कितना, कितनी, कितने, कैसे, कब,"
        " कौन, क्या, क्यों, कहाँ, evvalavu, eppadi, enna, eppo, எவ்வளவு, எப்படி, எப்போது, எப்போ, என்ன, எந்த, எது, எங்கே, ஏன், யார்",
    }
)
_MORE_THAN = re.compile(r"\b(more|above|over|zyada|jyada)\b|ज्यादा|अधिक|ऊपर|மேல்|அதிக")
#: The details of a document. Free words answer them.
DETAILS = frozenset({"invoice_number", "invoice_date", "place", "business_name"})
_HAS_DIGIT = re.compile(r"[A-Za-z0-9/._-]*\d[A-Za-z0-9/_-]*")
_AROUND_A_NAME = re.compile(
    r"^(it is|it's|its|the name is|name is|my name is|we are|in|at|from)\s+|\s+(है|में|से|hai|mein|me|se|ஆகும்|இல்)$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Reply:
    facts: CaseFacts
    #: Nothing else was said, so nobody has to read the message again.
    is_complete: bool = True
    #: Key of a sentence in ``wording.ANSWERS``, if the reply adds no fact.
    remark: str = ""


def is_short_reply(message: Message) -> bool:
    return message.length <= _SHORT


def asks_something(message: Message) -> bool:
    return message.is_question or bool(_ASKS.find(message.tokens)) or wants_to_import(message)


def read_reply(text: str, asked: NextQuestion, today: date) -> Reply | None:
    """The facts behind a reply, or None if it does not answer the open question."""
    message = Message(text)
    if not message.tokens:
        return None
    if message.length <= _SHORT and (exact := _with_label(text, asked.choices)):
        return Reply(exact.facts)
    first = _ANSWER.at(message.tokens, 0) if message.tokens else None
    kinds = {found.entry for found in _ANSWER.find(message.tokens)}
    is_short = is_short_reply(message)
    if "unsure" in kinds and is_short:
        unsure = next((choice for choice in asked.choices if choice.facts.unsure), None)
        return Reply(unsure.facts) if unsure else Reply(CaseFacts(), remark="look_it_up")
    if asks_something(message):
        return None
    if "stop" in kinds and message.length <= 3:
        return Reply(CaseFacts(), remark="stopped")
    if asked.id in DETAILS:
        return _detail(asked.id, message, today)
    if len(kinds & {"yes", "no"}) == 1 and _is_only_an_answer(message):
        facts = _yes_or_no(asked, is_yes="yes" in kinds)
        return Reply(facts) if facts else None
    if is_short and (facts := _with_words(message, asked)):
        return Reply(facts)
    if first and first.entry in {"yes", "no"} and (facts := _yes_or_no(asked, is_yes=first.entry == "yes")):
        return Reply(facts, is_complete=False)  # "Yes, from Gujarat": the rest may say more
    return None


# --- the choices --------------------------------------------------------------------------------------------------------


def _labels(choice: Choice) -> list[str]:
    return [label for label in (choice.label.en, choice.label.hi, choice.label.ta) if label]


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+|%|[\u0900-\u0dff]+", normalise(text)))


def _with_label(text: str, choices: Sequence[Choice]) -> Choice | None:
    wanted = _plain(text)
    return next((choice for choice in choices if wanted in map(_plain, _labels(choice))), None)


def is_small_talk(message: Message) -> bool:
    """Only words like "yes", "thank you" or "namaste"."""
    return bool(message.tokens) and _is_only_an_answer(message)


def _is_only_an_answer(message: Message) -> bool:
    answers = {i for found in _ANSWER.find(message.tokens) for i in range(found.first, found.last + 1)}
    return all(
        index in answers or token.text in _POLITE or not (token.is_word or token.is_number)
        for index, token in enumerate(message.tokens)
    )


def _yes_or_no(asked: NextQuestion, *, is_yes: bool) -> CaseFacts | None:
    if asked.id == "imports":
        # The tap "Yes, and we make the product here" says more than a plain "yes".
        return CaseFacts(all_indian=not is_yes)
    definite = [choice for choice in asked.choices if not choice.facts.unsure]
    yes = [choice for choice in definite if choice.label.en.startswith("Yes")]
    no = [choice for choice in definite if choice.label.en.startswith("No")]
    if not no and len(yes) == 1 and len(definite) == 2:
        no = [choice for choice in definite if choice not in yes]
    found = yes if is_yes else no
    return found[0].facts if len(yes) == 1 and len(found) == 1 else None


def _with_words(message: Message, asked: NextQuestion) -> CaseFacts | None:
    """The one choice that has all words of the reply. "Not from India" is no choice at all."""
    if asked.id == "share" and (share := _share(message)) is not None:
        return CaseFacts(foreign_share_pct=share)
    if message.denied:
        return None
    if asked.id == "material_origin" and len(message.countries) == 1:
        return _from_country(asked, message.countries[0].entry)
    words = set(tokenize(message.original))
    if not words:
        return None
    matching = [c for c in asked.choices if any(words <= set(tokenize(label)) for label in _labels(c))]
    return matching[0].facts if len(matching) == 1 else None


def _share(message: Message) -> float | None:
    """ "About 30 percent". "More than 30" has no upper end, and 100 is the only value that is surely not too low."""
    shares = [number.value for number in message.numbers if 0 <= number.value <= 100]
    if len(shares) != 1 or len(message.numbers) != 1:
        return None
    return 100 if _MORE_THAN.search(message.text) else shares[0]


def _from_country(asked: NextQuestion, country: str) -> CaseFacts | None:
    origin = origin_of(country)
    for choice in asked.choices:
        if choice.facts.materials and choice.facts.materials[0].origin == origin:
            code = "" if country == INDIA else country
            material = choice.facts.materials[0].model_copy(update={"country": code})
            return choice.facts.model_copy(update={"materials": [material]})
    return None


# --- details of a document ----------------------------------------------------------------------------------------------


def _detail(name: str, message: Message, today: date) -> Reply | None:
    if message.length > _SHORT:
        return None
    match name:
        case "invoice_number":
            value = _only_code(message) or amounts.invoice_number(message)
            return Reply(CaseFacts(invoice_number=value)) if value else None
        case "invoice_date":
            day = amounts.invoice_date(message, today)
            return Reply(CaseFacts(invoice_date=day)) if day else None
        case "place":
            cities = CITIES.find(message.tokens)
            place = cities[0].entry if cities else "" if message.numbers else _name(message.original)
            return Reply(CaseFacts(place=place[:100])) if place else None
        case _:
            firm = Reader(message.original, Case(), today).facts().business_name or _name(message.original)
            return Reply(CaseFacts(business_name=firm[:200])) if firm else None


def _only_code(message: Message) -> str:
    """ "It is 2045": the one word with a digit, unless the reply is a date."""
    codes = _HAS_DIGIT.findall(message.original)
    is_date = amounts.invoice_date(message, date.today()) is not None
    return codes[0].strip(".")[:60] if len(codes) == 1 and not is_date else ""


def _name(words: str) -> str:
    name = words.strip(" .,!।\"'“”")
    while (shorter := _AROUND_A_NAME.sub("", name).strip()) != name:
        name = shorter
    return name
