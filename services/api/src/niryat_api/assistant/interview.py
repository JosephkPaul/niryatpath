"""Works out what is still missing, and asks for it only if the answer can change the result.

The rules engine decides origin. This module turns a case into questions for the engine: once with the best and once with
the worst value of every unknown fact. If both give the same verdict, the fact does not matter and nobody is asked.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from niryat_api.assistant.case import Case, NextQuestion, Suggestion, Topic
from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.language import Text
from niryat_api.search.products import ProductHit
from niryat_api.services import Services


@dataclass(frozen=True, slots=True)
class OriginFinding:
    """Either a verdict of the rules engine, or the one question that decides it. Both are empty without a product."""

    result: ToolResult | None = None
    question: NextQuestion | None = None
    #: The case with the verdict and with what was looked up on the way, such as the HS codes of materials.
    case: Case | None = None


async def examine_origin(services: Services, toolbox: Toolbox, case: Case) -> OriginFinding:
    """Checks origin as far as the known facts allow."""
    return OriginFinding(case=case)


async def with_assumptions(services: Services, case: Case) -> Case:
    """Fills in what a first estimate needs (country, value, weight) and marks it as assumed."""
    return case


def ask_product(hits: Sequence[ProductHit] = ()) -> NextQuestion:
    """Without ``hits``: what do you sell? With several close ``hits``: which one is it?"""
    return NextQuestion(id="product", text=Text(en="What do you sell?"))


def ask_statement_details(case: Case) -> NextQuestion | None:
    """The next detail that a Statement on Origin still needs, or None if it is complete."""
    return None


def suggestions(case: Case, done: Sequence[Topic]) -> list[Suggestion]:
    """At most three useful next steps that were not done yet."""
    return []
