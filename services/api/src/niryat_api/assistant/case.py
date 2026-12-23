"""The case: everything the assistant knows about one export.

People describe an export in a few words, by voice, with a tap or with a document. Each of them adds facts to the same
case, so nobody has to fill in a form, and the assistant only asks for a fact that would change its answer.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from niryat_api.assistant.understanding.places import country_name
from niryat_api.assistant.understanding.work import operation_label
from niryat_api.language import Text
from niryat_api.search.text import tokenize

Topic = Literal[
    "overview", "duty", "origin", "requirements", "market", "cost", "statement", "plan", "services", "general"
]
ServiceKind = Literal["", "it", "other"]
Verdict = Literal["", "QUALIFIES", "NEEDS_REVIEW", "DOES_NOT_QUALIFY"]
Source = Literal["said", "tapped", "shown", "found", "assumed"]

#: Stands for foreign materials that the user has not named yet.
UNNAMED_MATERIAL = "imported materials"


class Material(BaseModel):
    """Something the product is made from."""

    name: str = Field(max_length=200, description="In plain English words, for example 'cotton yarn'")
    hs_code: str = Field(default="", pattern=r"^(\d{4,10})?$")
    origin: Literal["india", "eu", "other", "unknown"] = "unknown"
    country: str = Field(default="", pattern=r"^([A-Z]{2})?$", description="ISO code, if the user named one")
    share_pct: float | None = Field(
        default=None, ge=0, le=100, description="Its share of the ex-works price of the product"
    )


class CaseFacts(BaseModel):
    """What one message, one tap or one document adds. An empty field means: nothing said about it."""

    product: str = Field(default="", max_length=200, description="In plain English words")
    hs_code: str = Field(default="", pattern=r"^(\d{6,10})?$")
    service: ServiceKind = Field(
        default="", description="What the user sells, if it is a service and no product"
    )
    destination: str = Field(default="", pattern=r"^([A-Z]{2})?$", description="ISO code of the EU country")
    value_eur: float | None = Field(default=None, gt=0, le=1e9, description="Value of the shipment")
    net_weight_kg: float | None = Field(default=None, gt=0)

    materials: list[Material] = Field(default_factory=list, max_length=60)
    all_indian: bool | None = Field(default=None, description="False if any material comes from abroad")
    foreign_share_pct: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="All foreign materials together, as a share of the ex-works price. After a tap it is the highest"
        " share that the answer allows, so that a check with it stays on the safe side.",
    )
    operations: list[str] | None = Field(
        default=None,
        max_length=60,
        description="Production steps done in India (codes of data/reference/operations.json). An empty list means: none",
    )
    wholly_obtained: bool | None = Field(default=None, description="Grown, caught, farmed or mined in India")
    rule_id: str = Field(default="", max_length=200, description="If the product has several origin rules")

    business_name: str = Field(default="", max_length=200)
    business_address: str = Field(default="", max_length=400)
    iec: str = Field(default="", pattern=r"^([A-Z0-9]{10})?$")
    importer_name: str = Field(default="", max_length=200)
    importer_address: str = Field(default="", max_length=400)
    invoice_number: str = Field(default="", max_length=60)
    invoice_date: date | None = None
    place: str = Field(default="", max_length=100)

    unsure: list[str] = Field(
        default_factory=list,
        description="Questions that the user could not answer. They are not asked again.",
    )


class Case(CaseFacts):
    """All facts so far, with a note where each one comes from."""

    product_name: Text = Text(en="")
    known_from: dict[str, Source] = Field(
        default_factory=dict,
        description="For each filled field: said, tapped, shown in a document, found by us, or assumed",
    )
    verdict: Verdict = Field(default="", description="Result of the last origin check with these facts")
    criterion: Literal["", "WO", "PSR"] = ""


class Choice(BaseModel):
    """An answer that the user can give with one tap."""

    label: Text
    facts: CaseFacts = CaseFacts()


class NextQuestion(BaseModel):
    """The one fact that would change the answer most. People can also answer in their own words or with a document."""

    id: str
    text: Text
    why: Text = Text(en="")
    choices: list[Choice] = Field(default_factory=list, max_length=4)


class Suggestion(BaseModel):
    """Something the assistant offers to do next: a new message about ``topic``, or a page of the app."""

    label: Text
    topic: Topic | None = None
    link: str = ""


class Step(BaseModel):
    """One visible piece of work, for example "Found your product: cotton T-shirts (HS 6109 10)"."""

    id: str
    state: Literal["active", "done", "failed"]
    text: Text


# --- adding facts -------------------------------------------------------------------------------------------------------

#: Facts about how this one product is made. They do not carry over to another product.
_PRODUCTION = (
    "materials",
    "all_indian",
    "foreign_share_pct",
    "operations",
    "wholly_obtained",
    "rule_id",
)
#: Which fact answers a question that the user was unsure about before. Other questions have the name of their fact.
_ANSWERS = {
    "steps": "operations",
    "imports": "all_indian",
    "share": "foreign_share_pct",
    "grown": "wholly_obtained",
    "rule": "rule_id",
}


def _known(facts: CaseFacts) -> dict[str, Any]:
    """The filled fields. No steps at all and "no" are answers too, an empty list of materials is not."""
    values = {name: getattr(facts, name) for name in CaseFacts.model_fields if name != "unsure"}
    return {
        name: value
        for name, value in values.items()
        if value not in (None, "") and not (name == "materials" and value == [])
    }


def _is_other_product(case: Case, new: dict[str, Any]) -> bool:
    """Another code, or without a code other words: "T-shirts" is still the "cotton T-shirt" of before."""
    code, words = new.get("hs_code", ""), new.get("product", "")
    if code and case.hs_code:
        return bool(code[:6] != case.hs_code[:6])
    if not words or code or not (case.product or case.product_name.en):
        return False
    known = set(
        tokenize(f"{case.product} {case.product_name.en} {case.product_name.hi} {case.product_name.ta}")
    )
    return not set(tokenize(words)) <= known


def _same_material(a: Material, b: Material) -> bool:
    """ "yarn" and "cotton yarn" are the same material, "cotton yarn" and "polyester yarn" are not."""
    first, second = set(tokenize(a.name)), set(tokenize(b.name))
    return first <= second or second <= first


def _joined(old: Material, new: Material) -> Material:
    """What the new one says, completed with what only the old one knew."""
    filled = {
        "name": max(old.name, new.name, key=lambda name: len(tokenize(name))),
        "hs_code": new.hs_code or old.hs_code,
        "share_pct": old.share_pct if new.share_pct is None else new.share_pct,
    }
    if new.origin == "unknown":
        filled |= {"origin": old.origin, "country": old.country}
    return new.model_copy(update=filled)


def _with_materials(known: list[Material], new: list[Material]) -> list[Material]:
    """Adds materials. Nothing is dropped silently, because a forgotten foreign material makes a wrong promise."""
    merged = list(known)
    for material in new:
        index = next((i for i, old in enumerate(merged) if _same_material(old, material)), None)
        if index is None:
            merged.append(material)
        else:
            merged[index] = _joined(merged[index], material)
    if any(m.origin == "other" and m.name != UNNAMED_MATERIAL for m in new):
        merged = [m for m in merged if m.name != UNNAMED_MATERIAL]  # now they have names
    return merged[:60]


def _is_answered(question: str, new: dict[str, Any]) -> bool:
    """ "The zips are Indian" does not tell where the leather is from, so each question about materials looks closer."""
    materials: list[Material] = new.get("materials", [])
    match question:
        case "imports":
            return "all_indian" in new or any(m.origin in ("other", "eu") for m in materials)
        case "material_origin":
            return any(m.origin != "unknown" for m in materials)
        case "material_code":
            return any(m.hs_code for m in materials)
        case _:
            return _ANSWERS.get(question, question) in new


def _is_the_product(material: Material, case: Case, new: dict[str, Any]) -> bool:
    """ "Shrimp from Vietnam" contradicts "caught in India". "Bags from China" for packing the shrimp does not."""
    product = f"{new.get('product') or case.product} {case.product_name.en}"
    return material.origin != "india" and bool(set(tokenize(material.name)) & set(tokenize(product)))


def _reconcile_production(update: dict[str, Any], case: Case, new: dict[str, Any]) -> None:
    """New facts can contradict old ones. The newest statement wins, and what it rules out is forgotten."""
    if any(m.origin in ("other", "eu") for m in new.get("materials", [])):
        update["all_indian"] = False
        if "wholly_obtained" not in new and any(_is_the_product(m, case, new) for m in new["materials"]):
            update["wholly_obtained"] = None
    elif new.get("all_indian") is True:
        update["materials"] = [m for m in update.get("materials", case.materials) if m.origin == "india"]
        update["foreign_share_pct"] = None
    if "operations" in new and case.known_from.get("rule_id") == "found" and "rule_id" not in new:
        update["rule_id"] = ""  # it was derived from the old steps


def merge(case: Case, facts: CaseFacts, source: Source) -> Case:
    """Adds facts to a case and notes where they come from. New facts win, except that an assumption never does."""
    new = _known(facts)
    if source == "assumed":
        sure = {name for name in _known(case) if case.known_from.get(name) != "assumed"}
        new = {name: value for name, value in new.items() if name not in sure}
    base, unsure = case, set(case.unsure)
    if new.get("service") or _is_other_product(case, new):
        base, unsure = case.model_copy(update=_without_product()), set()
    update = dict(new)
    if base.service and not new.get("service") and (new.get("product") or new.get("hs_code")):
        update["service"] = ""  # now it is about goods
    if base.hs_code.startswith(new.get("hs_code", "-")):
        update["hs_code"] = base.hs_code  # the eight digits of before say more than six
    if "materials" in new:
        update["materials"] = _with_materials(base.materials, new["materials"])
    _reconcile_production(update, base, new)
    if (base is not case or "value_eur" in new) and case.known_from.get("net_weight_kg") == "assumed":
        update.setdefault("net_weight_kg", None)  # it was calculated from the old product and value

    unsure = {question for question in unsure if not _is_answered(question, new)}
    merged = base.model_copy(update=update | {"unsure": sorted(unsure | set(facts.unsure))})
    sources = case.known_from | dict.fromkeys([name for name in update if update[name] is not None], source)
    merged.known_from = {name: sources[name] for name in _known(merged) if name in sources}
    if any(getattr(merged, name) != getattr(case, name) for name in ("hs_code", "unsure", *_PRODUCTION)):
        merged.verdict, merged.criterion = "", ""
    return merged


def _without_product() -> dict[str, Any]:
    empty = Case()
    names = ("product", "hs_code", "product_name", "verdict", "criterion", *_PRODUCTION)
    return {name: getattr(empty, name) for name in names}


# --- the case in words --------------------------------------------------------------------------------------------------

_ORIGIN_WORDS = {"india": "from India", "eu": "from the EU", "other": "from outside India and the EU"}
_VERDICT_WORDS = {
    "QUALIFIES": "the product qualifies",
    "NEEDS_REVIEW": "still open",
    "DOES_NOT_QUALIFY": "the product does not qualify as described",
}


def _material_words(material: Material) -> str:
    place = country_name(material.country).en if material.country else ""
    words = [
        material.name,
        f"(HS {material.hs_code})" if material.hs_code else "",
        f"from {place}" if place else _ORIGIN_WORDS.get(material.origin, ""),
        f"{material.share_pct:g} % of the price" if material.share_pct is not None else "",
    ]
    return " ".join(filter(None, words))


def case_words(case: Case) -> str:
    """The case in short English lines: for the prompt of the writer, and as evidence for the check of its numbers."""
    product = case.product_name.en or case.product
    lines = {
        "product": ("Product", " ".join(filter(None, [product, case.hs_code and f"(HS {case.hs_code})"]))),
        "service": (
            "Sells",
            {"it": "IT services, no goods", "other": "a service, no goods", "": ""}[case.service],
        ),
        "destination": (
            "Country of the buyer",
            country_name(case.destination).en if case.destination else "",
        ),
        "value_eur": ("Value of the shipment", f"EUR {case.value_eur:,.0f}" if case.value_eur else ""),
        "net_weight_kg": ("Net weight", f"{case.net_weight_kg:,.0f} kg" if case.net_weight_kg else ""),
        "materials": ("Materials", "; ".join(map(_material_words, case.materials))),
        "all_indian": ("All materials are Indian", {True: "yes", False: "no", None: ""}[case.all_indian]),
        "foreign_share_pct": (
            "Foreign materials",
            # 100 stands for "more than the limit of the rule", which is no number to repeat.
            f"at most {case.foreign_share_pct:g} % of the price"
            if (case.foreign_share_pct or 100) < 100
            else "",
        ),
        "operations": (
            "Steps done in India",
            ", ".join(operation_label(code) for code in case.operations or []),
        ),
        "wholly_obtained": (
            "Grown, caught or farmed in India",
            {True: "yes", False: "no", None: ""}[case.wholly_obtained],
        ),
        "verdict": ("Origin check", _VERDICT_WORDS.get(case.verdict, "")),
        "business_name": ("Business", case.business_name),
        "importer_name": ("Buyer", case.importer_name),
        "invoice_number": ("Invoice", case.invoice_number),
        "invoice_date": ("Invoice date", f"{case.invoice_date:%d %B %Y}" if case.invoice_date else ""),
        "place": ("Place", case.place),
    }
    assumed = {name for name, source in case.known_from.items() if source == "assumed"}
    return "\n".join(
        f"{label}: {value}{' (assumed)' if name in assumed else ''}"
        for name, (label, value) in lines.items()
        if value
    )
