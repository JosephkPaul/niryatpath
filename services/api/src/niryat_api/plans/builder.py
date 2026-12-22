"""Collects the facts for a plan, and writes a plan from them without a language model."""

from __future__ import annotations

import asyncio
from datetime import date

from tradecore.compliance import Severity, requirements_for

from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.summaries import euro
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.errors import AppError
from niryat_api.plans.schemas import ExportPlan, PlanRequest, PlanStep


async def collect_evidence(toolbox: Toolbox, request: PlanRequest) -> list[ToolResult]:
    """All tools at once. A tool that fails is left out, for example when there are no trade statistics."""
    code = request.product_code
    results = await asyncio.gather(
        toolbox.duty_savings(code, value_eur=request.yearly_value_eur),
        toolbox.origin_rule(code),
        toolbox.eu_requirements(code),
        toolbox.market_position(code),
        toolbox.search_notes("How to prepare before the agreement starts, proof of origin and records", code),
        return_exceptions=True,
    )
    evidence = []
    for result in results:
        if isinstance(result, ToolResult):
            evidence.append(result)
        elif not isinstance(result, AppError):
            raise result
    return evidence


def _fact(evidence: list[ToolResult], tool: str, *labels: str) -> str:
    facts = [f for result in evidence if result.tool == tool for f in result.facts]
    found = [
        f"{f.label}: {f.value.rstrip('.')}"
        for f in facts
        if not labels or any(f.label.startswith(label) for label in labels)
    ]
    return ". ".join(found) + "." if found else ""


def _verdict(evidence: list[ToolResult]) -> tuple[str, bool]:
    duty = next((result for result in evidence if result.tool == "duty_savings"), None)
    if duty is None or not duty.data:
        return "The product has several duty rates. Choose the exact 8-digit code to see your saving.", False
    return duty.summary, float(duty.data["total_saving_eur"]) > 0


def write_plan(evidence: list[ToolResult], request: PlanRequest, start: date) -> ExportPlan:
    """A complete plan from checked facts. Less elegant than a crew, but free, instant and always right."""
    summary, saves = _verdict(evidence)
    code = request.product_code
    rules = requirements_for(code)
    blockers = [rule for rule in rules if rule.severity is Severity.BLOCKER]
    opening = f"{start:%B %Y}"
    steps = [
        PlanStep(
            when="Now",
            action="Confirm the 8-digit code with your customs broker",
            why="Duty, origin rule and EU requirements all depend on the code.",
            owner="customs broker",
        ),
        PlanStep(
            when="Now",
            action="List every material with its HS code, value and country, and run the origin check",
            why="Only products that count as Indian get the lower duty.",
            owner="you",
        ),
        PlanStep(
            when="Next month",
            action="Ask suppliers for written proof of origin",
            why="Without proof, customs treats a material as foreign.",
            owner="supplier",
        ),
    ]
    steps += [
        PlanStep(
            when="Next two months",
            action=f"Prepare the evidence for: {rule.title}",
            why=rule.summary,
            owner="you",
        )
        for rule in blockers[:2]
    ]
    if saves:
        steps.append(
            PlanStep(
                when=f"Three months before {opening}",
                action="Offer your buyer a price that shares the duty saving",
                why="The buyer pays the duty, so the saving is a strong argument in the talks.",
                owner="you",
            )
        )
    steps.append(
        PlanStep(
            when=f"From {opening}, if the agreement starts as expected",
            action="Put the Statement on Origin on the invoice and keep the records",
            why="The buyer needs it to claim the lower duty.",
            owner="you",
        )
    )
    return ExportPlan(
        summary=" ".join(
            [
                summary,
                "The agreement lowers your buyer's cost."
                if saves
                else "The agreement brings no duty advantage here.",
                f"Start with this EU rule: {blockers[0].title}."
                if blockers
                else "No EU rule blocks this product.",
            ]
        ),
        market=_fact(evidence, "market_position") or "There are no EU import statistics for this product.",
        price=_fact(evidence, "duty_savings", "Normal", "Duty today", "Under", "Duty by year", "Saving"),
        origin=_fact(evidence, "origin_rule", "Rule", "Option") or "The origin rule could not be loaded.",
        rules=[f"{rule.title}: {rule.summary}" for rule in rules[:5]],
        steps=steps,
        risks=[
            f"The start in {opening} is a forecast. Do not sign prices that only work with the lower duty.",
            "A wrong origin statement can lead to back duty and penalties for the buyer.",
            f"Exchange rates can change more than the duty saving{_shipment(request)}.",
        ],
    )


def _shipment(request: PlanRequest) -> str:
    return f" on {euro(request.yearly_value_eur)} a year" if request.yearly_value_eur else ""
