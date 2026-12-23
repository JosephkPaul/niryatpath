"""The shape of an export plan. Structured output keeps every plan complete and easy to show."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from niryat_api.assistant.schemas import ToolResult


class PlanRequest(BaseModel):
    product_code: str = Field(pattern=r"^\d{6,10}$")
    destination: str = Field(default="DE", pattern=r"^[A-Z]{2}$")
    yearly_value_eur: float | None = Field(default=None, gt=0, le=1_000_000_000)


class PlanStep(BaseModel):
    when: str = Field(description="For example 'Now' or 'Three months before the start'")
    action: str = Field(description="One concrete action, starting with a verb")
    why: str = Field(description="One sentence")
    owner: Literal["you", "supplier", "buyer", "customs broker"]


class ExportPlan(BaseModel):
    """Written by the crew or by the rules."""

    summary: str = Field(description="Three sentences: is it worth it, the main advantage, the main obstacle")
    market: str = Field(
        description="Size of the market, India's position and the strongest of the five countries we compare, in 2 to 4 sentences"
    )
    price: str = Field(
        description="Duty today and under the agreement, and how to use the saving in price talks"
    )
    origin: str = Field(description="What the product must fulfil to count as Indian, in plain words")
    rules: list[str] = Field(description="The EU rules that matter most, one sentence each")
    steps: list[PlanStep] = Field(description="5 to 8 steps in the order of time")
    risks: list[str] = Field(description="2 to 4 risks, one sentence each")


class PlanDocument(BaseModel):
    """What we store and show: the plan with its evidence."""

    product_code: str
    product_name: str
    destination: str
    plan: ExportPlan
    evidence: list[ToolResult]
    written_by: Literal["crew", "rules"]
    checks: list[str] = Field(default_factory=list)
