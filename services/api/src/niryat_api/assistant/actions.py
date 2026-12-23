"""What the assistant can do for a case. Every action runs one tool, and says what it assumed or what it needs to know."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from niryat_api.assistant.case import Case, NextQuestion, Topic
from niryat_api.assistant.interview import examine_origin, with_assumptions
from niryat_api.assistant.questions import ask_exact_code, ask_weight
from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.service_offer import service_offer
from niryat_api.assistant.state import Context
from niryat_api.assistant.summaries import step_line
from niryat_api.assistant.wording import CODE_NEEDED, NEEDS_AN_ANSWER, PARTS
from niryat_api.domain.landed_cost import LandedCostRequest
from niryat_api.errors import Unprocessable
from niryat_api.language import Text


@dataclass(frozen=True, slots=True)
class Done:
    """The outcome of an action. ``found`` holds only the fields of the case that it changed."""

    line: Text
    results: Sequence[ToolResult] = ()
    question: NextQuestion | None = None
    found: dict[str, Any] = field(default_factory=dict)
    assumed: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class Task:
    case: Case
    topics: Sequence[Topic]
    #: The user asked something in words. After a tap or a "yes" they only want to get on.
    is_question: bool = False


Action = Callable[[Context, Task], Awaitable[Done]]


def _known(case: Case, name: str) -> Any:
    """The value that the user gave. An assumption of an earlier answer may have to be calculated again."""
    return None if case.known_from.get(name) == "assumed" else getattr(case, name)


def _assumed(before: Case, after: Case, names: Sequence[str]) -> tuple[dict[str, Any], list[str]]:
    """The assumptions that an action used: as fields for the case, and those of them that are new to the user."""
    used = [name for name in names if after.known_from.get(name) == "assumed"]
    values = {name: getattr(after, name) for name in used}
    fields = {**values, "known_from": dict.fromkeys(used, "assumed")} if used else {}
    return fields, [name for name in used if getattr(before, name) != values[name]]


async def _duty(context: Context, task: Task) -> Done:
    case = task.case
    estimate = await with_assumptions(context.services, case)
    result = await context.toolbox.duty_savings(
        case.hs_code, _known(case, "value_eur"), estimate.net_weight_kg
    )
    if "years" not in result.data:  # several duties in this group, or one that is not in euro or by weight
        is_asked = "duty" in task.topics and "choices" in result.data and "hs_code" not in case.unsure
        return Done(step_line(result), [result], ask_exact_code() if is_asked else None)
    names = ["value_eur"] if result.data["today_eur"] else []
    if "kg" in result.data["normal_duty_text"]:
        names.append("net_weight_kg")
    found, new = _assumed(case, estimate, names)
    return Done(step_line(result), [result], found=found, assumed=new)


async def _origin(context: Context, task: Task) -> Done:
    case = task.case
    finding = await examine_origin(context.services, context.toolbox, case)
    found: dict[str, Any] = {}
    if finding.case is not None:
        found = finding.case.model_dump(mode="json", include={"materials", "rule_id", "verdict", "criterion"})
        if case.rule_id != finding.case.rule_id:
            found["known_from"] = {"rule_id": "found"}
    if finding.result is not None:
        return Done(step_line(finding.result), [finding.result], found=found)
    # Whoever asks about origin gets the rule at once. Everybody else only sees the question, which is easier to read.
    rule = (
        [await context.toolbox.origin_rule(case.hs_code)]
        if task.is_question and "origin" in task.topics
        else []
    )
    return Done(NEEDS_AN_ANSWER, rule, finding.question, found)


async def _requirements(context: Context, task: Task) -> Done:
    case = task.case
    result = await context.toolbox.eu_requirements(case.hs_code)
    return Done(step_line(result), [result])


async def _market(context: Context, task: Task) -> Done:
    case = task.case
    result = await context.toolbox.market_position(case.hs_code)
    return Done(step_line(result), [result])


async def _opportunities(context: Context, _: Task) -> Done:
    result = await context.toolbox.best_opportunities()
    return Done(step_line(result), [result])


async def _cost(context: Context, task: Task) -> Done:
    case = task.case
    estimate = await with_assumptions(context.services, case)
    if estimate.net_weight_kg is None:
        return Done(PARTS["cost"], question=ask_weight(case))
    shipment = LandedCostRequest(
        code=case.hs_code,
        destination=estimate.destination,
        goods_value_eur=Decimal(str(estimate.value_eur)),
        net_weight_kg=Decimal(str(estimate.net_weight_kg)),
    )
    try:
        result = await context.toolbox.landed_cost(shipment)
    except Unprocessable as error:
        if "choices" not in error.extra or "hs_code" in case.unsure:
            raise
        return Done(CODE_NEEDED.fill(part=PARTS["cost"]), question=ask_exact_code())
    names = ["destination", "value_eur"]
    if "kg" in result.data["today_duty_text"]:
        names.append("net_weight_kg")
    found, new = _assumed(case, estimate, names)
    return Done(step_line(result), [result], found=found, assumed=new)


async def _services(context: Context, task: Task) -> Done:
    case, settings = task.case, context.services.settings
    offer = service_offer(
        case.service,
        case.destination,
        settings.entry_into_force,
        is_in_force=settings.agreement_in_force,
    )
    return Done(PARTS["services"], [offer])


ACTIONS: dict[str, Action] = {
    "duty": _duty,
    "origin": _origin,
    "requirements": _requirements,
    "market": _market,
    "opportunities": _opportunities,
    "cost": _cost,
    "services": _services,
}
_OF_AN_OVERVIEW = ("duty", "origin", "requirements", "market")


def actions_for(topics: Sequence[Topic], case: Case) -> list[str]:
    """The actions that answer these topics. Almost everything needs a product."""
    if "services" in topics:
        return ["services"]
    if not case.hs_code:
        return ["opportunities"] if "market" in topics else []
    wanted = [*(_OF_AN_OVERVIEW if "overview" in topics else ()), *topics]
    return [name for name in dict.fromkeys(wanted) if name in ACTIONS]
