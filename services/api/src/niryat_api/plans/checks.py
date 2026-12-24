"""What every plan has to pass, whoever wrote it: no number, date or code that is not in the evidence."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from niryat_api.assistant.guard import check_answer
from niryat_api.assistant.schemas import ToolResult
from niryat_api.plans.schemas import ExportPlan, PlanRequest


def problems_in(text: str, evidence: Sequence[ToolResult], request: PlanRequest) -> list[str]:
    context = (
        f"{request.product_code} {request.yearly_value_eur or ''} {date.today().year} {date.today().year + 1}"
    )
    return check_answer(text, question=context, results=evidence, sources=[])


def missing_rival(market: str, evidence: Sequence[ToolResult]) -> list[str]:
    """Weak models like to guess here, and a wrong rival would lead to a wrong price strategy."""
    rival = next((f.value for r in evidence for f in r.facts if f.label.startswith("Strongest rival")), "")
    if rival and rival.split(" with ")[0] not in market:
        return [f"The market section must name the strongest rival from the facts: {rival}."]
    return []


def check_plan(plan: ExportPlan, evidence: Sequence[ToolResult], request: PlanRequest) -> list[str]:
    steps = [f"{step.when}: {step.action}. {step.why}" for step in plan.steps]
    text = "\n".join([plan.summary, plan.market, plan.price, plan.origin, *plan.rules, *steps, *plan.risks])
    return problems_in(text, evidence, request) + missing_rival(plan.market, evidence)
