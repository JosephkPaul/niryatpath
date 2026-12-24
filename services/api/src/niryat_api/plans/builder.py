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


def _result(evidence: list[ToolResult], tool: str) -> ToolResult | None:
    return next((result for result in evidence if result.tool == tool), None)


def _saves(evidence: list[ToolResult]) -> bool:
    """If the agreement makes the product cheaper for the buyer."""
    duty, market = _result(evidence, "duty_savings"), _result(evidence, "market_position")
    if duty and duty.data and "total_saving_eur" in duty.data:
        return float(duty.data["total_saving_eur"]) > 0
    # Several 8-digit codes with different duties: the trade statistics know the average of the group.
    return bool(market and market.data and market.data.get("yearly_saving_eur", 0) > 0)


def _market(evidence: list[ToolResult]) -> str:
    market = _result(evidence, "market_position")
    if market is None:
        return "There are no EU import statistics for this product."
    growth = [f"{fact.label}: {fact.value}." for fact in market.facts if fact.label.startswith("Growth")]
    return " ".join([market.summary, *growth])


def _price(evidence: list[ToolResult], saves: bool) -> str:
    duty = _result(evidence, "duty_savings")
    if duty is None or not duty.data:
        return "The duty could not be loaded."
    if "choices" in duty.data:
        lines = [f"{fact.label}: {fact.value}" for fact in duty.facts if fact.label.startswith("HS ")]
        return " ".join([duty.summary, *lines, "Confirm your 8-digit code before you quote a price."])
    data = duty.data
    if not saves:
        return f"{duty.summary} Win the order with quality, delivery time and price."
    today = f"Your buyer pays {data['normal_duty_text']} duty today"
    if data["today_basis"] == "GSP":
        today = f"Your buyer pays {data['gsp_duty_text']} duty today with your GSP proof of origin, and {data['normal_duty_text']} without it"
    return (
        f"{today}. Under the agreement: {data['staging']['label']} {duty.summary} "
        "The buyer pays the duty, so you can ask for part of this saving when you agree on the price."
    )


def _origin(evidence: list[ToolResult]) -> str:
    """The rule in full. A condition stays with its options, because they are only valid together."""
    origin = _result(evidence, "origin_rule")
    if origin is None or not origin.data or not origin.data.get("rules"):
        return "The origin rule could not be loaded."
    parts = []
    for rule in origin.data["rules"]:
        ways = ", or: ".join(option.rstrip(".") for option in rule["options"])
        condition = rule["condition"]
        if condition.lower() in ("other", "others"):
            parts.append(f"For all other goods: {ways}.")
        elif condition:
            parts.append(f"For goods “{condition[0].lower()}{condition[1:]}”: {ways}.")
        else:
            parts.append(f"{ways}.")
    opening = "Your product counts as Indian if it fulfils this rule."
    return " ".join([opening, *parts, "Check it with your real materials before you promise a lower duty."])


def write_plan(evidence: list[ToolResult], request: PlanRequest, start: date) -> ExportPlan:
    """A complete plan from checked facts. Less elegant than a crew, but free, instant and always right."""
    duty, saves = _result(evidence, "duty_savings"), _saves(evidence)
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
                duty.summary if duty else "",
                "The agreement lowers your buyer's cost."
                if saves
                else "The agreement brings no duty advantage here.",
                f"Start with this EU rule: {first[0].title}." if (first := blockers or rules) else "",
            ]
        ),
        market=_market(evidence),
        price=_price(evidence, saves),
        origin=_origin(evidence),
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
