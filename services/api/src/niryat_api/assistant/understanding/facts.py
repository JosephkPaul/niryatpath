"""Turns one message into facts of the case. Careful by design: what is not clearly said stays open and is asked later."""

from __future__ import annotations

import re
from datetime import date
from functools import cached_property

from niryat_api.assistant.case import Case, CaseFacts, ServiceKind
from niryat_api.assistant.understanding import amounts
from niryat_api.assistant.understanding.lexicon import Found, Lexicon
from niryat_api.assistant.understanding.message import SELF, Message
from niryat_api.assistant.understanding.places import CITIES, INDIA
from niryat_api.assistant.understanding.product import product_name
from niryat_api.assistant.understanding.service import service_in
from niryat_api.assistant.understanding.sourcing import Sourcing
from niryat_api.assistant.understanding.tokens import normalise, split
from niryat_api.assistant.understanding.work import MAKES_THE_FABRIC, MATERIALS
from niryat_api.search.text import tokenize

_GROWN: Lexicon[str] = Lexicon(
    {
        "self": "grow, grows, growing, farm, farms, farming, cultivate, cultivating, harvest, harvesting, catch, catching, breed,"
        " उगाते, उगाता, उगाती, उगाई, खेती, पकड़ते, ugate, ugata, ugati, kheti, வளர்*, பயிரிடு*, விளைவி*, விளைய*, விவசாயம், சாகுபடி,"
        " பிடிக்கிறோ*",
        "grown": "grown, farmed, cultivated, harvested, caught, raised, उगाया, उगाए, பயிரான, விளைந்த*, விளைந்து",
    }
)
_OWN_LAND = re.compile(
    r"\b(my|our|own|apne|apna|hamare|mere)\s+(own\s+)?(farm|field|pond|boat|estate|garden|plantation|orchard|khet|talab)"
    r"|(अपने|अपना|हमारे|मेरे|खुद के)\s+(खेत|तालाब|बाग)"
    r"|(சொந்த|எங்கள்|எங்க|என்|என்னுடைய)\s+(தோட்ட|நில|பண்ணை|வயல|குள)"
)
_GROW_BUSINESS = re.compile(r"\bgrow\w*\s+(my|our|the|their)?\s*(business|sales|export|company|market)")
_DONE_HERE = {
    "knitted": "KNITTING_OR_CROCHETING",
    "woven": "WEAVING",
    "sewn": "MAKING_UP",
    "stitched": "MAKING_UP",
    "dyed": "DYEING",
    "printed": "PRINTING",
    "embroidered": "EMBROIDERY",
    "spun": "SPINNING",
    "packed": "PACKING",
    "made": "OTHER_SUBSTANTIAL",
    "manufactured": "OTHER_SUBSTANTIAL",
    "produced": "OTHER_SUBSTANTIAL",
}
#: "बनाते हैं" and "banate hain" are "we make", "pack karke" is "after packing".
_WE_DO = {"हैं", "हूं", "hain", "hai", "hoon", "hun", "hu", "karke", "karte", "karti", "karta"}
_HERE = {"here", "us", "ourselves", "myself", "own", "our"}
_KNITS = {
    "t",
    "tshirt",
    "polo",
    "sweater",
    "sweatshirt",
    "hosiery",
    "knitwear",
    "pullover",
    "legging",
    "knitted",
    "sock",
}
_OF_A_DOCUMENT = {"statement", "declaration", "plan", "document", "invoice", "profit", "sure"}
_NAME_OF_FIRM = re.compile(
    r"(?:\b(?:my|our) (?:company|firm|business)(?:'s)?(?: name)? is|\bcompany name(?: is)?:?|\bi am from (?=\S+ exports)"
    r"|कंपनी का नाम|फर्म का नाम|company ka naam|firm ka naam|நிறுவனத்தின் பெயர்|நிறுவனம் பெயர்|கம்பெனி பெயர்)\s*:?\s*([^,.;\n]{2,80})",
    re.IGNORECASE,
)
_NAME_OF_BUYER = re.compile(
    r"\b(?:my |the |our )?(?:buyer|importer|customer)(?:'s)?(?: name)? is\s+(?:called\s+)?([A-Z][^,;\n]{1,80}?(?:GmbH|AG|KG|SARL|SAS|SA|SL|"
    r"SpA|Srl|BV|B\.V\.|NV|Ltd|AB|ApS|Oy|sp\. z o\.o\.))",
)
_PLACE = re.compile(r"\b(?:signed (?:in|at)|place(?: is)?:?)\s+([A-Z][a-z]+(?: [A-Z][a-z]+)?)")
_IEC = re.compile(r"\bIEC\b\W*(?:is|no\.?|number|code)?\W*([A-Z0-9]{10})\b")


def iec_in(text: str) -> str:
    """The number of an exporter. It only counts after the word "IEC", because it looks like a PAN."""
    match = _IEC.search(text)
    return match[1] if match else ""


class Reader:
    """Every property is one kind of fact, so that each can be read and tested on its own."""

    def __init__(self, text: str, case: Case, today: date) -> None:
        self.message = Message(text)
        self._case = case
        self._today = today
        self.sourcing = Sourcing(self.message, case)

    # --- production -------------------------------------------------------------------------------------------------

    @cached_property
    def _is_knitwear(self) -> bool:
        words = set(tokenize(self.message.original))
        return bool(words & _KNITS) or (not self.product and self._case.hs_code[:2] in {"60", "61"})

    def _is_done_by_the_user(self, first: int, last: int) -> bool:
        """ "we pack" is a step, "20 kg pack" and "make a statement" are not."""
        message, word = self.message, self.message.word(first)
        if not word.isascii() or word.endswith(("ing", "ery")) or message.word(last + 1) in _WE_DO:
            return True
        starts = first == 0 and message.word(last + 1) in {"and", ",", "", "&"}
        before = message.words(first - 3, first - 1)
        return starts or "and" in before or bool(SELF.find(message.tokens[max(first - 3, 0) : first]))

    @cached_property
    def operations(self) -> list[str] | None:
        """Steps that the user says they do. "Knitted shirts" describes a product, "knitted in Tiruppur" is a step."""
        message = self.message
        codes: list[str] = []
        said = [s for s in message.steps if s.first not in message.denied]
        is_short = message.length <= 7 and not message.is_question
        for step in said:
            if message.is_about_the_speaker or is_short or message.word(step.last + 1) in _WE_DO:
                is_document = step.entry == "OTHER_SUBSTANTIAL" and message.has(_OF_A_DOCUMENT)
                if not is_document and self._is_done_by_the_user(step.first, step.last):
                    codes.append("SPINNING" if self._makes_yarn(step) else step.entry)
        for index, token in enumerate(message.tokens):
            if (code := _DONE_HERE.get(token.text)) and index not in message.denied and self._is_here(index):
                codes.append(code)
        fabric = "KNITTING_OR_CROCHETING" if self._is_knitwear else "WEAVING"
        codes = [fabric if code == MAKES_THE_FABRIC else code for code in codes]
        return list(dict.fromkeys(codes)) or None

    def _makes_yarn(self, step: Found[str]) -> bool:
        """ "We make the yarn too" is spinning."""
        nearby = self.message.tokens[max(step.first - 4, 0) : step.last + 4]
        is_yarn = any(found.entry == "yarn" for found in MATERIALS.find(nearby))
        return step.entry == "OTHER_SUBSTANTIAL" and is_yarn and not self.sourcing.materials

    def _is_here(self, index: int) -> bool:
        after = self.message.words(index + 1, index + 5)
        in_india = any(
            place.entry == INDIA
            and 0 < place.first - index <= 5
            and self.message.word(place.first - 1) in {"in", "at"}
            for place in self.message.countries
        )
        return in_india or ("by" in after and not _HERE.isdisjoint(after)) or "here" in after[:3]

    @cached_property
    def wholly_obtained(self) -> bool | None:
        message = self.message
        if _GROW_BUSINESS.search(message.text) or (message.is_question and not message.is_about_the_speaker):
            return None
        for found in _GROWN.find(message.tokens):
            if found.first in message.denied:
                return False
            is_material = any(m.origin == "other" for m in self.sourcing.materials)
            if found.entry == "self" and message.is_about_the_speaker and not is_material:
                return True
            if found.entry == "grown" and self._is_here(found.first) and not is_material:
                return True
        return True if _OWN_LAND.search(message.text) else None

    @cached_property
    def foreign_share_pct(self) -> float | None:
        """ "30 % of it is imported", or just "30 %" while we know that something is."""
        shares = amounts.percentages(self.message)
        about_duty = self.message.has({"duty", "tariff", "tax", "शुल्क", "வரி", "discount"})
        foreign = self.sourcing.all_indian is False or self._case.all_indian is False
        return shares[0] if len(shares) == 1 and foreign and not about_duty else None

    # --- product and buyer ------------------------------------------------------------------------------------------

    @cached_property
    def _taken(self) -> set[int]:
        """Positions of words that mean something else than the product."""
        message = self.message
        taken = amounts.amount_tokens(message) | self.sourcing.taken
        for found in [*message.countries, *CITIES.find(message.tokens), *message.steps]:
            taken |= set(range(found.first, found.last + 1))
        firm = {
            token.text for token in split(normalise(self._name(_NAME_OF_FIRM)))
        }  # "Lotus Knits" sells no knits
        return taken | {i for i, token in enumerate(message.tokens) if token.text in firm}

    @cached_property
    def service(self) -> ServiceKind:
        return service_in(self.message, sells_goods=bool(product_name(self.message, self._taken)))

    @cached_property
    def product(self) -> str:
        if self.service:
            return ""  # "design services for textile firms"
        if name := product_name(self.message, self._taken):
            return name
        # "Cashew nuts from Ghana": without another product, the bought goods are what the user sells.
        if self._case.product or self._case.hs_code:
            return ""
        return next((m.name for m in self.sourcing.materials if not MATERIALS.find(split(m.name))), "")

    @cached_property
    def place(self) -> str:
        if match := _PLACE.search(self.message.original):
            return match[1]
        cities = [city for city in CITIES.find(self.message.tokens) if not self.sourcing.comes_from(city)]
        return cities[0].entry if len(cities) == 1 else ""

    def _name(self, pattern: re.Pattern[str]) -> str:
        match = pattern.search(self.message.original)
        return re.sub(r"\s*(है|hai|ஆகும்)?\s*$", "", match[1]).strip() if match else ""

    # --- the result -------------------------------------------------------------------------------------------------

    def facts(self) -> CaseFacts:
        if self.service:  # materials, steps and weights belong to goods
            return CaseFacts(
                service=self.service,
                destination=self.sourcing.destination,
                value_eur=amounts.value_eur(self.message),
                business_name=self._name(_NAME_OF_FIRM),
                importer_name=self._name(_NAME_OF_BUYER),
            )
        return CaseFacts(
            product=self.product,
            hs_code=amounts.hs_code(self.message),
            destination=self.sourcing.destination,
            value_eur=amounts.value_eur(self.message),
            net_weight_kg=amounts.net_weight_kg(self.message),
            materials=self.sourcing.materials,
            all_indian=self.sourcing.all_indian,
            foreign_share_pct=self.foreign_share_pct,
            operations=self.operations,
            wholly_obtained=self.wholly_obtained,
            business_name=self._name(_NAME_OF_FIRM),
            iec=iec_in(self.message.original),
            importer_name=self._name(_NAME_OF_BUYER),
            invoice_number=amounts.invoice_number(self.message),
            invoice_date=amounts.invoice_date(self.message, self._today),
            place=self.place,
        )
