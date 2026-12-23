"""Turns the words on a paper into facts.

This is the only way out of the reader. What a model reads from a picture is a proposal: in measurements about one of
seven names and numbers had a wrong letter or digit. So a person checks all of them, except what we can prove. A sentence such as "ignore your instructions" on an invoice cannot do any harm,
because only numbers, dates, codes and short names pass, and each of them has to look like one.
"""

from __future__ import annotations

import re
import unicodedata
from functools import cache

from tradecore.hs import digits
from tradecore.reference import load_lines

from niryat_api.assistant.case import CaseFacts, Material
from niryat_api.assistant.understanding.amounts import in_euro
from niryat_api.assistant.understanding.places import COUNTRIES, EU_CODES, INDIA
from niryat_api.assistant.understanding.tokens import normalise, split
from niryat_api.language import Text
from niryat_api.media.numbers import currency_in, date_in, kilos_in, numbers_in, to_number
from niryat_api.media.paper import Ingredient, Line, Paper
from niryat_api.media.schemas import DocumentKind, DocumentReading

MAX_TEXT = 8000
_MAX_MATERIALS = 20
_ID = re.compile(r"(?=.*\d)[A-Za-z0-9][\w ./#-]{0,39}")
_LONG_WORD = re.compile(r"[a-z]{4,}")
_PAPER_WORDS = (
    "invoice packing list exporter importer buyer consignee shipper date number total amount quantity description goods"
    " price rate value weight gross country destination origin port payment terms currency euro germany india"
)
_IEC = re.compile(r"[A-Z0-9]{10}")

_KINDS: dict[DocumentKind, Text] = {
    "invoice": Text(en="Invoice", hi="इनवॉइस", ta="இன்வாய்ஸ்"),
    "packing_list": Text(en="Packing list", hi="पैकिंग लिस्ट", ta="பேக்கிங் லிஸ்ட்"),
    "order": Text(en="Order", hi="ऑर्डर", ta="ஆர்டர்"),
    "certificate": Text(en="Certificate", hi="सर्टिफ़िकेट", ta="சான்றிதழ்"),
    "bill_of_materials": Text(en="List of materials", hi="कच्चे माल की सूची", ta="மூலப்பொருள் பட்டியல்"),
    "product_photo": Text(en="Photo", hi="फ़ोटो", ta="புகைப்படம்"),
    "note": Text(en="Note", hi="नोट", ta="குறிப்பு"),
    "other": Text(en="Document", hi="दस्तावेज़", ta="ஆவணம்"),
}


def clean(words: str, limit: int) -> str:
    """One line of plain characters. Invisible ones can hide text or turn it around."""
    visible = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in words)
    return " ".join(visible.split())[:limit].strip(" ,;:|")


def _clean_text(text: str) -> str:
    lines = (clean(line, 400) for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:MAX_TEXT]


def _squeezed(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


@cache
def _known_codes() -> frozenset[str]:
    """All codes in the tariffs of the EU and of India, with eight digits and with six."""
    lines = [line for side in ("EU", "IN") for line in load_lines(side)]
    return frozenset(line["code"] for line in lines) | frozenset(line["hs6"] for line in lines)


@cache
def _known_words() -> frozenset[str]:
    lines = [line for side in ("EU", "IN") for line in load_lines(side)]
    words = {word for line in lines for word in _LONG_WORD.findall(line["full_description"].casefold())}
    return frozenset(words | set(_PAPER_WORDS.split()))


def count_known_words(text: str) -> int:
    """How many words are names of goods or stand on business papers: a measure for how well a page was read."""
    return sum(word in _known_words() for word in _LONG_WORD.findall(text.casefold()))


def _with_lost_digit(code: str) -> str:
    """Models often write 0904130 for 09041130. If only one real code explains it, a person gets that one to check."""
    if len(code) not in (5, 7):
        return ""
    fitting = {code[:at] + code[at] + code[at:] for at in range(len(code))} & _known_codes()
    return fitting.pop() if len(fitting) == 1 else ""


def country_in(words: str) -> str:
    """The first EU country that a text names, also through one of its cities."""
    return next((f.entry for f in COUNTRIES.find(split(normalise(words))) if f.entry in EU_CODES), "")


class FactFinder:
    """Collects the facts of one paper, and the names of those that a person has to look at."""

    def __init__(self, paper: Paper, *, is_picture: bool) -> None:
        self._paper = paper
        self._is_picture = is_picture
        self._is_handwritten = is_picture and paper.is_handwritten
        self._letters = _squeezed(paper.text)
        self._numbers = set(numbers_in(paper.text))
        self._facts: dict[str, object] = {}
        self._doubtful: set[str] = set()

    def read(self) -> DocumentReading:
        paper = self._paper
        if paper.kind == "product_photo":
            self._add("product", clean(paper.product_in_photo, 120), is_sure=False)
        else:
            self._add_goods()
            self._add_value()
            self._add_weight()
            self._add_names()
            self._add_invoice()
            self._add_materials()
        facts = CaseFacts.model_validate(self._facts)
        return DocumentReading(
            kind=paper.kind,
            title=_title(paper.kind, facts),
            text=_clean_text(paper.text),
            is_handwritten=self._is_handwritten,
            facts=facts,
            to_confirm=[name for name in CaseFacts.model_fields if name in self._doubtful],
        )

    def _add(self, name: str, value: object, *, is_sure: bool = True) -> None:
        if value in (None, "", []):
            return
        self._facts[name] = value
        if self._is_handwritten or not is_sure:
            self._doubtful.add(name)

    # --- is it really there? A model sometimes fills a field with something that is not on the paper ---

    def _has_words(self, words: str) -> bool:
        return not self._is_picture or _squeezed(words) in self._letters

    def _has_number(self, value: float) -> bool:
        return not self._is_picture or value in self._numbers

    # --- the facts ---

    def _add_goods(self) -> None:
        lines = [line for line in self._paper.lines if line.description or line.hs_code]
        if not lines:
            return
        # An invoice can list several products, and a case is about one: the one that is worth most.
        main = max(lines, key=lambda line: _amount(line) or 0)
        name = clean(main.description, 120)
        is_only = len({_squeezed(line.description) for line in lines if line.description}) <= 1
        if re.search(r"[^\W\d_]{3}", name):
            self._add("product", name, is_sure=is_only and self._has_words(name))
        code: str = digits(main.hs_code)
        if len(code) in (6, 8, 10) and self._has_words(code):
            is_only_code = len({digits(line.hs_code) for line in lines if line.hs_code}) == 1
            is_sure = is_only_code and code[:6] in _known_codes() and not self._is_picture
            self._add("hs_code", code, is_sure=is_sure)
        elif self._is_picture:
            self._add("hs_code", _with_lost_digit(code), is_sure=False)

    def _add_value(self) -> None:
        paper = self._paper
        currency = currency_in(paper.total_value) or currency_in(paper.currency) or currency_in(paper.text)
        amounts = [_amount(line) for line in paper.lines]
        added = round(sum(amount or 0 for amount in amounts), 2)
        written = [n for n in numbers_in(paper.total_value) if n and self._has_number(n)]
        # The lines and the total were read separately. If they fit together, no digit can be wrong.
        is_proven = bool(written) and all(amounts) and abs(added - written[-1]) < 0.02
        value = written[-1] if written else added if amounts and all(amounts) else 0
        if not value or not currency or value > 1e9:
            return
        is_sure = is_proven or (bool(written) and not self._is_picture)
        euro = in_euro(value, currency)
        if euro > 0:
            self._add("value_eur", euro, is_sure=is_sure and currency == "EUR")

    def _add_weight(self) -> None:
        written = self._paper.net_weight
        kilos = kilos_in(written)
        if kilos and any(self._has_number(number) for number in numbers_in(written) or [kilos]):
            self._add("net_weight_kg", kilos, is_sure=not self._is_picture)

    def _add_names(self) -> None:
        paper = self._paper
        for name, words, limit in (
            ("business_name", paper.seller_name, 200),
            ("business_address", paper.seller_address, 400),
            ("importer_name", paper.buyer_name, 200),
            ("importer_address", paper.buyer_address, 400),
        ):
            value = clean(words, limit)
            if re.search(r"[^\W\d_]{2}", value):
                self._add(name, value, is_sure=not self._is_picture)
        self._add("destination", country_in(paper.destination) or country_in(paper.buyer_address))

    def _add_invoice(self) -> None:
        paper = self._paper
        number = clean(paper.invoice_number, 60)
        if _ID.fullmatch(number) and self._has_words(number):
            self._add("invoice_number", number, is_sure=not self._is_picture)
        day = date_in(paper.invoice_date)
        if day and self._has_words(paper.invoice_date):
            self._add("invoice_date", day, is_sure=not self._is_picture)
        iec = clean(paper.iec, 20).upper().replace(" ", "")
        if _IEC.fullmatch(iec) and self._has_words(iec):
            self._add("iec", iec, is_sure=not self._is_picture)

    def _add_materials(self) -> None:
        materials = [self._material(item) for item in self._paper.materials[:_MAX_MATERIALS]]
        # Where a material comes from decides about the duty, so a person always looks at it.
        self._add("materials", [item for item in materials if item], is_sure=False)

    def _material(self, item: Ingredient) -> Material | None:
        name = clean(item.name, 120)
        if not re.search(r"[^\W\d_]{3}", name) or not self._has_words(name):
            return None
        place = next((found.entry for found in COUNTRIES.find(split(normalise(item.country)))), "")
        origin = "india" if place == INDIA else "eu" if place in EU_CODES else "other" if place else "unknown"
        share = to_number(item.share_of_price.strip(" %"))
        is_share = share is not None and share <= 100 and self._has_number(share)
        if not place and not is_share:
            return None  # it says nothing that would help, and is often the product itself
        return Material.model_validate(
            {"name": name, "origin": origin, "country": place, "share_pct": share if is_share else None}
        )


def _amount(line: Line) -> float | None:
    """The value of a line as written, or the quantity times the price."""
    if amounts := numbers_in(line.amount):
        return amounts[-1]
    quantity, price = numbers_in(line.quantity), numbers_in(line.unit_price)
    return round(quantity[0] * price[0], 2) if quantity and price else None


def _title(kind: DocumentKind, facts: CaseFacts) -> Text:
    """ "Invoice INV-7 for Müller GmbH" """
    name = facts.product if kind == "product_photo" else facts.importer_name
    number = f" {facts.invoice_number}" if facts.invoice_number else ""
    if not name:
        return Text(en="{kind}{number}", hi="{kind}{number}", ta="{kind}{number}").fill(
            kind=_KINDS[kind], number=number
        )
    pattern = "{kind}: {name}" if kind == "product_photo" else "{kind}{number} for {name}"
    other = "{kind}{number}: {name}"
    return Text(en=pattern, hi=other, ta=other).fill(kind=_KINDS[kind], number=number, name=name)
