"""Who comes from where: the country of the buyer, and the countries of the materials."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import Literal

from niryat_api.assistant.case import UNNAMED_MATERIAL, Case, Material
from niryat_api.assistant.understanding.lexicon import Found, Lexicon
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.places import EU_CODES, INDIA
from niryat_api.assistant.understanding.product import goods_at, product_word
from niryat_api.assistant.understanding.tokens import normalise, split
from niryat_api.assistant.understanding.work import MATERIALS, MODIFIERS
from niryat_api.search.text import english_keywords, is_tamil, tamil_sound

ABROAD = ""

_WORDS: Lexicon[str] = Lexicon(
    {
        "buyer": "buyer, customer, client, order, importer, enquiry, inquiry, खरीदार, ग्राहक, पूछताछ, बायर, ऑर्डर, kharidar, வாங்குபவர், ஆர்டர், கஸ்டமர், பையர்",
        "foreign": "imported, foreign, import, importing, abroad, overseas, outside india, videsh, videshi, विदेश, विदेशी, आयातित, आयात,"
        " इंपोर्ट, इंपोर्टेड, इम्पोर्टेड, வெளிநாடு, வெளிநாட்டு, இறக்குமதி, இம்போர்ட், இம்போர்ட்டட்",
        "everything": "everything, all, fully, completely, entirely, whole, sab, sabhi, sara, saara, sare, pura, poora, सब, सभी, सारा, सारी,"
        " सारे, पूरा, पूरी, पूरे, எல்லாம், எல்லா, எல்லாமே, அனைத்து, அனைத்தும், முழுவதும், முழுக்க, முற்றிலும்",
        "bought": "buy, buying, purchase, bought, kharidte, खरीदते, खरीदता, खरीदती, வாங்கு*, வாங்கி",
        "except": "except, excluding, apart from, other than, besides, सिवाय, छोड़कर, தவிர",
        "duty": "duty, duties, tax, tariff, शुल्क, வரி",
        "sold": "export, exported, ship, shipped, sell, sold, send, sent, निर्यात, बेचते, भेजते, ஏற்றுமதி, விற்*, அனுப்பு*",
    }
)
_AND = {"and", ",", "aur", "और", "व", "மற்றும்", "or"}
_BEFORE_SOURCE, _BEFORE_BUYER = {"from"}, {"to", "for", "in", "into"}
_AFTER_SOURCE = {"से", "se", "का", "की", "के", "ka", "ki", "ke", "वाला", "वाली", "wala", "wali"}
_IS = {"है", "हैं", "hai", "hain"}
_AFTER_BUYER = {"को", "में", "मे", "ko", "mein", "me"}
_REACH = 5


@dataclass(frozen=True, slots=True)
class _Mention:
    """A material in the text, with the words that belong to its name."""

    name: str
    first: int
    last: int


@dataclass(frozen=True, slots=True)
class _Origin:
    """A place or a word like "imported", and on which side its material stands."""

    country: str
    first: int
    last: int
    is_postposed: bool  # "yarn from China" in English; in Hindi and Tamil the country comes first


def origin_of(country: str) -> Literal["india", "eu", "other"]:
    """What a country means for the rules of origin."""
    return "india" if country == INDIA else "eu" if country in EU_CODES else "other"


class Sourcing:
    """Reads one message in the light of the case so far."""

    def __init__(self, message: Message, case: Case) -> None:
        self._message = message
        self._case = case

    # --- small helpers ----------------------------------------------------------------------------------------------

    @cached_property
    def _signs(self) -> dict[int, str]:
        return {i: f.entry for f in _WORDS.find(self._message.tokens) for i in range(f.first, f.last + 1)}

    def _near(self, sign: str, positions: Iterable[int]) -> bool:
        return any(self._signs.get(position) == sign for position in positions)

    @cached_property
    def _mentions(self) -> list[_Mention]:
        tokens, found = self._message.tokens, []
        for match in MATERIALS.find(tokens):
            first, names = match.first, [match.entry]
            while first > 0 and (more := MODIFIERS.at(tokens, first - 1)) and more.entry not in names[0]:
                first, names = first - 1, [more.entry, *names]
            is_generic = match.entry == UNNAMED_MATERIAL
            found.append(_Mention(match.entry if is_generic else " ".join(names), first, match.last))
        return found

    def _is_material_ahead(self, position: int) -> bool:
        return any(m.first <= position <= m.last for m in self._mentions)

    # --- countries --------------------------------------------------------------------------------------------------

    def _is_source(self, place: Found[str]) -> bool:
        message, first, last = self._message, place.first, place.last
        if self._near("buyer", [*range(first - 4, first), last + 1, last + 2]):
            return False
        before, after = message.word(first - 1), message.word(last + 1)
        made_in = before == "in" and message.word(first - 2) == "made"
        if before in _BEFORE_SOURCE or (
            made_in and place.entry != INDIA
        ):  # "made in Jaipur" is about the product
            return True
        if is_tamil(message.word(last)) and tamil_sound(message.word(last)).endswith(("irntu", "iruntu")):
            return True
        if after in _AFTER_SOURCE and (after in {"से", "se"} or self._is_material_ahead(last + 2)):
            return True
        if (
            after in {"", ","}
            and before not in _BEFORE_BUYER
            and place.entry not in EU_CODES
            and place.entry != INDIA
        ):
            return any(mention.last == first - 1 for mention in self._mentions)  # "fabric China"
        if after in _AFTER_SOURCE and message.word(last + 2) in _IS:  # "the fabric is of Bangladesh"
            return any(0 < first - mention.last <= _REACH for mention in self._mentions)
        return before not in _BEFORE_BUYER and self._is_material_ahead(last + 1)

    def comes_from(self, place: Found[str]) -> bool:
        """Is this the place where a material was bought, instead of the place of the user or the buyer?"""
        return any(origin.first <= place.first <= origin.last for origin in self._origins)

    @cached_property
    def destination(self) -> str:
        """The first EU country that is not the source of a material. A place with "to" in front comes first."""
        places = [p for p in self._message.countries if p.entry in EU_CODES and not self._is_source(p)]
        marked = [p for p in places if self._message.word(p.first - 1) in {"to", "for"}]
        return next((place.entry for place in [*marked, *places]), "")

    @cached_property
    def _origins(self) -> list[_Origin]:
        found = [
            _Origin(p.entry, p.first, p.last, is_postposed=self._message.word(p.first - 1) in {"from", "in"})
            for p in self._message.countries
            if self._is_source(p)
        ]
        # "चीनी" alone is sugar, but in front of a material it is Chinese.
        found += [
            _Origin("CN", i, i, is_postposed=False)
            for i, token in enumerate(self._message.tokens)
            if token.text in {"चीनी", "chini", "cheeni"} and self._is_material_ahead(i + 1)
        ]
        found += [
            _Origin(ABROAD, i, i, is_postposed=self._message.word(i - 1) in {"are", "is", "from"})
            for i, sign in self._signs.items()
            if sign == "foreign" and i not in self._message.denied and self._signs.get(i + 1) != "duty"
        ]
        return sorted(found, key=lambda origin: origin.first)

    # --- materials --------------------------------------------------------------------------------------------------

    def _chain(self, mention: _Mention, step: int) -> list[_Mention]:
        """ "zips, buttons and lining from China": all of them are from China."""
        chain = [mention]
        while True:
            edge = chain[-1].first - 1 if step < 0 else chain[-1].last + 1
            # Tamil says "zip-um buckle-um" and needs no word for "and" in between.
            is_joined = self._message.word(edge).endswith("ும்") and chain[-1].last - chain[-1].first == 0
            edge -= step if is_joined else 0
            beyond = [m for m in self._mentions if (m.last if step < 0 else m.first) == edge + step]
            if not (is_joined or self._message.word(edge) in _AND) or not beyond:
                return chain
            chain.append(beyond[0])

    def _belonging_to(self, origin: _Origin) -> list[_Mention]:
        before = [m for m in self._mentions if 0 < origin.first - m.last <= _REACH]
        after = [m for m in self._mentions if 0 < m.first - origin.last <= _REACH]
        if origin.is_postposed:
            return self._chain(before[-1], -1) if before else after[:1]
        if after:
            return self._chain(after[0], 1)
        return self._chain(before[-1], -1) if before else []

    def _goods_next_to(self, origin: _Origin) -> range:
        """ "cashew nuts from Ghana": a material that is a product itself."""
        gap = 2 if origin.is_postposed else 1  # "from" stands in between, "kaju Vietnam se" has nothing there
        before = range(origin.first - gap, origin.first - gap - 2, -1)
        after = range(origin.last + 1, origin.last + 4)
        for position in [*before, *after] if origin.is_postposed else [*after, *before]:
            if goods := goods_at(self._message, position):
                return goods
        return range(0)

    @property
    def materials(self) -> list[Material]:
        return self._materials_and_positions[0]

    @property
    def taken(self) -> set[int]:
        """Positions of the words that name a material, so they do not name the product."""
        return self._materials_and_positions[1]

    @cached_property
    def _materials_and_positions(self) -> tuple[list[Material], set[int]]:
        if parts := self._parts_in_own_words():
            return parts, set(range(len(self._message.tokens)))
        named: dict[_Mention, Material] = {}
        extra: list[Material] = []
        taken = {o.first for o in self._origins}
        # A country says more than the word "imported", so "zips imported from China" are from China.
        for origin in sorted(self._origins, key=lambda o: o.country == ABROAD):
            kind = origin_of(origin.country)
            country = "" if kind == "india" else origin.country
            mentions = self._belonging_to(origin)
            for mention in mentions:
                named.setdefault(mention, Material(name=mention.name, origin=kind, country=country))
            if not mentions and kind != "india" and origin.country and (goods := self._goods_next_to(origin)):
                words = " ".join(product_word(self._message, position) for position in goods)
                extra.append(Material(name=words, origin=kind, country=country))
                taken |= set(goods)
        for mention in self._mentions:
            if mention in named or mention.first in self._message.denied:
                continue
            if self._near("except", range(mention.first - 4, mention.last + 3)) or self._answers_which_parts:
                named[mention] = Material(name=mention.name, origin="other")
            elif self._near("bought", range(mention.first - 3, mention.last + 3)):
                named[mention] = Material(name=mention.name)
        ordered = [named[mention] for mention in self._mentions if mention in named]
        materials = {material.name: material for material in [*extra, *ordered]}
        unnamed = materials.get(UNNAMED_MATERIAL)
        if unnamed and (len(materials) > 1 or unnamed.origin in ("india", "unknown")):
            del materials[UNNAMED_MATERIAL]
        taken |= {position for m in named for position in range(m.first, m.last + 1)}
        return list(materials.values()), taken

    @cached_property
    def _answers_which_parts(self) -> bool:
        """The user said that some parts are imported, and has not named them yet."""
        named = [m for m in self._case.materials if m.origin != "india" and m.name != UNNAMED_MATERIAL]
        is_open = self._case.all_indian is False or bool(self._case.materials)
        return bool(self._case.hs_code) and is_open and not named and not self._message.is_question

    def _parts_in_own_words(self) -> list[Material]:
        """Everything in a short answer to "which parts?" is a part, even a word that no table knows."""
        message = self._message
        is_waiting = self._answers_which_parts and self._case.all_indian is False
        says_more = message.numbers or message.steps or self._signs or message.denied or message.countries
        if not is_waiting or says_more or message.length > 8 or len(message.vocabulary & _SMALL_TALK) > 0:
            return []
        parts = re.split(r"\s*(?:,|\band\b|\baur\b|और|மற்றும்)\s*", normalise(message.original).strip(" ."))
        names = [name for part in parts for name in _material_names(part)]
        return [Material(name=name[:200], origin="other") for name in names if name]

    # --- everything together ----------------------------------------------------------------------------------------

    @cached_property
    def all_indian(self) -> bool | None:
        """True for "everything is Indian" and "nothing imported", False as soon as something comes from abroad."""
        if any(material.origin in ("other", "eu") for material in self.materials):
            return False
        if self._message.is_question and not self._message.is_about_the_speaker:
            return None
        denied = self._message.denied
        if any(
            s == "foreign" and i in denied and self._signs.get(i + 1) != "duty"
            for i, s in self._signs.items()
        ):
            return True
        for place in self._message.countries:
            if place.entry == INDIA and place.first not in denied and self._is_all_from(place):
                return True
        return None

    def _is_all_from(self, place: Found[str]) -> bool:
        positions = range(place.first - 6, place.last + 7)
        if self._near("sold", positions) or self._near("except", positions):
            return False
        words = self._message.words(place.first - 4, place.last + 4)
        fully = any(pct == "100" for pct in words) and not _PERCENT_WORDS.isdisjoint(words)
        only = "only" in words and self._is_material_ahead(place.last + 1)
        over = self._message.word(place.first - 1) == "over"  # "all over India"
        return not over and (fully or only or self._near("everything", positions))


def english_material(words: str) -> str:
    """One name for the same thing, so that "API" is not added next to "active ingredient"."""
    found = MATERIALS.find(split(normalise(words)))
    is_whole = len(found) == 1 and found[0].last - found[0].first + 1 == len(words.split())
    return found[0].entry if is_whole else words.strip()


def _material_names(words: str) -> list[str]:
    """The English names from our table if it knows all the words, else the user's own words."""
    known = [found.entry for found in MATERIALS.find(split(words))]
    return known if known and len(words.split()) <= len(known) + 1 else [english_keywords(words).strip()]


_PERCENT_WORDS = {"%", "percent", "प्रतिशत", "फीसदी", "சதவீதம்"}
_SMALL_TALK = frozenset(
    "yes no ok okay thanks sure know idea haan nahi pata yes, हां नहीं पता ठीक ஆம் ஆமாம் இல்லை சரி தெரியாது தெரியவில்லை help why"
    " what".split()
)
