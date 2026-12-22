"""The conversations about origin that the tests go through. ``record_engine.py`` records the engine's answers to them."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

from niryat_api.assistant.case import Case, CaseFacts, Material, merge
from niryat_api.assistant.interview import OriginFinding, examine_origin
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.language import Text
from niryat_api.services import Services

PRODUCTS = {
    "T-shirts": "610910",
    "leather bags": "420221",
    "shrimp": "030617",
    "turmeric": "091030",
    "steel bottles": "732393",
    "gold jewellery": "711319",
    "car parts": "870899",
    "medicines": "300490",
    "tiles": "690721",
    "basmati rice": "100630",
    "prepared shrimp": "160521",
    "shirts": "620520",
    "steel pipes": "730630",
    "carpets": "570110",
}

#: The catalogue's names of natural products. They are their own material, so the engine gets this name.
NAMES = {
    "shrimp": "Frozen shrimp and prawns",
    "turmeric": "Turmeric",
    "basmati rice": "Milled rice (basmati and others)",
    "prepared shrimp": "Prepared shrimp",
}

#: What people say on their own before anything is asked.
STARTS = {
    "nothing": CaseFacts(),
    "imports something": CaseFacts(all_indian=False),
    "a part of unknown origin": CaseFacts(materials=[Material(name="buttons")]),
    "zips from China": CaseFacts(materials=[Material(name="zip", origin="other", country="CN")]),
}

YARN = Material(name="yarn", origin="other", country="CN")
FABRIC = Material(name="fabric", origin="other", country="CN")
KNITTED_AND_SEWN = ["KNITTING_OR_CROCHETING", "MAKING_UP"]

#: What people say in one sentence, and the verdict that follows from it without a single question.
SAID = {
    "knits and sews Chinese yarn": (
        "T-shirts",
        CaseFacts(operations=KNITTED_AND_SEWN, materials=[YARN]),
        "QUALIFIES",
    ),
    "only sews Chinese fabric": (
        "T-shirts",
        CaseFacts(operations=["MAKING_UP"], materials=[FABRIC]),
        "DOES_NOT_QUALIFY",
    ),
    "sews fabric from Italy": (
        "shirts",
        CaseFacts(operations=["MAKING_UP"], materials=[Material(name="fabric", origin="eu", country="IT")]),
        "QUALIFIES",
    ),
    "weaves and sews": ("shirts", CaseFacts(operations=["WEAVING", "MAKING_UP"]), "QUALIFIES"),
    "bags with Chinese zips": (
        "leather bags",
        CaseFacts(
            operations=["OTHER_SUBSTANTIAL"], materials=[Material(name="zip", origin="other", country="CN")]
        ),
        "QUALIFIES",
    ),
    "bags, everything Indian": ("leather bags", CaseFacts(all_indian=True), "QUALIFIES"),
    "bags, bought and packed": (
        "leather bags",
        CaseFacts(all_indian=False, operations=["PACKING"]),
        "DOES_NOT_QUALIFY",
    ),
    "bottles from Chinese steel": (
        "steel bottles",
        CaseFacts(
            operations=["OTHER_SUBSTANTIAL"],
            materials=[Material(name="steel sheet", origin="other", country="CN")],
        ),
        "QUALIFIES",
    ),
    "jewellery from Swiss gold": (
        "gold jewellery",
        CaseFacts(
            operations=["OTHER_SUBSTANTIAL"], materials=[Material(name="gold", origin="other", country="CH")]
        ),
        "QUALIFIES",
    ),
    "tablets with a Chinese ingredient": (
        "medicines",
        CaseFacts(
            operations=["OTHER_SUBSTANTIAL"],
            materials=[Material(name="active ingredient", origin="other", country="CN")],
        ),
        "QUALIFIES",
    ),
    "tiles with Spanish glaze": (
        "tiles",
        CaseFacts(
            operations=["OTHER_SUBSTANTIAL"], materials=[Material(name="glaze", origin="eu", country="ES")]
        ),
        "QUALIFIES",
    ),
    "shrimp from an Indian farm": ("shrimp", CaseFacts(wholly_obtained=True), "QUALIFIES"),
    "shrimp from Vietnam": (
        "shrimp",
        CaseFacts(materials=[Material(name="shrimp", origin="other", country="VN")]),
        "DOES_NOT_QUALIFY",
    ),
    "turmeric from an Indian field": ("turmeric", CaseFacts(wholly_obtained=True), "QUALIFIES"),
    "rice from an Indian field": ("basmati rice", CaseFacts(wholly_obtained=True), "QUALIFIES"),
}

#: Answers in free words to "which parts or materials do you import?".
IN_WORDS = [
    CaseFacts(materials=[Material(name="zip", origin="other", country="CN")]),
    CaseFacts(materials=[Material(name="mirror work", origin="other")]),
]


@dataclass(frozen=True, slots=True)
class Step:
    """One examination: the case before it, how we got there, and what came out."""

    case: Case
    path: tuple[str, ...]
    finding: OriginFinding


async def walk_everything(services: Services) -> None:
    """Every conversation that the tests replay."""
    for product in PRODUCTS:
        for facts in STARTS.values():
            async for _ in walk(services, start(product, facts)):
                pass
    for product, facts, _ in SAID.values():
        await examine_origin(services, Toolbox(services), start(product, facts))


def start(product: str, facts: CaseFacts) -> Case:
    name = Text(en=NAMES.get(product, product))
    return merge(Case(product=product, hs_code=PRODUCTS[product], product_name=name), facts, "said")


def answers(finding: OriginFinding) -> list[tuple[str, Case]]:
    """Every case that the answers to a question lead to."""
    assert finding.question is not None
    assert finding.case is not None
    cases = [(c.label.en, merge(finding.case, c.facts, "tapped")) for c in finding.question.choices]
    if finding.question.id == "materials":
        cases += [(facts.materials[0].name, merge(finding.case, facts, "said")) for facts in IN_WORDS]
    return cases


async def walk(services: Services, case: Case, path: tuple[str, ...] = ()) -> AsyncIterator[Step]:
    """Goes through every possible conversation from this case on."""
    assert len(path) < 8, f"an endless conversation: {path}"
    finding = await examine_origin(services, Toolbox(services), case)
    yield Step(case, path, finding)
    if finding.question is not None:
        for label, next_case in answers(finding):
            async for step in walk(services, next_case, (*path, label)):
                yield step
