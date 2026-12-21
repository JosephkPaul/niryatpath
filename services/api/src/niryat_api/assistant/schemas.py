"""Data that flows through the assistant."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

Topic = Literal["duty", "origin", "requirements", "market", "statement", "general"]
Language = Literal["en", "hi"]


class Fact(BaseModel):
    """A checked value. Every number in an answer has to come from a fact or from a cited note."""

    label: str
    value: str
    label_hi: str = ""


class ToolResult(BaseModel):
    """What a tool returns: short facts for the model and the reader, complete data for programs."""

    tool: str
    title: str
    summary: str = Field(default="", description="The result in one sentence")
    summary_hi: str = ""
    facts: list[Fact]
    link: str = Field(default="", description="Page of the web app with the full result")
    data: dict[str, Any] = Field(default_factory=dict)

    def as_text(self) -> str:
        lines = [self.title, self.summary, *(f"- {fact.label}: {fact.value}" for fact in self.facts)]
        return "\n".join(line for line in lines if line)


class Source(BaseModel):
    """A passage of a curated note that an answer can cite as [number]."""

    number: int
    passage_id: str
    title: str
    heading: str
    text: str
    confidence: str
    url: str
    publisher: str


class StatementDetails(BaseModel):
    """Details for a Statement on Origin, as far as the user has given them."""

    invoice_number: str = ""
    invoice_date: date | None = None
    place: str = ""
    importer_name: str = ""


class Plan(BaseModel):
    """What a question needs. A model or simple rules fill it in, and code acts on it."""

    topics: list[Topic] = Field(
        default=["general"],
        description=(
            "duty: EU customs duty, savings, prices. origin: does a product count as Indian, foreign materials."
            " requirements: EU certificates, labels, safety, chemicals, carbon, forests. market: demand, competitors,"
            " which products to export. statement: the user asks you to prepare a Statement on Origin document."
            " general: everything else about the agreement or exporting."
        ),
    )
    product: str = Field(
        default="", description="The product in 1 to 5 English words, or empty if none is named"
    )
    hs_code: str = Field(default="", description="HS code, only if the user wrote one")
    shipment_value_eur: float | None = Field(
        default=None, description="Only if the user gave a value in euro"
    )
    net_weight_kg: float | None = Field(default=None, description="Only if the user gave a weight")
    searches: list[str] = Field(
        default_factory=list, description="1 to 3 short English search queries for the knowledge base"
    )
    off_topic: bool = Field(
        default=False, description="True if the question has nothing to do with trade, exporting or this app"
    )
    statement: StatementDetails = Field(default_factory=StatementDetails)


class Answer(BaseModel):
    """The checked result of one question."""

    text: str
    outcome: Literal["answered", "clarify", "refused", "approval", "fallback"]
    language: Language = "en"
    topics: list[Topic] = Field(default_factory=list)
    product_code: str = ""
    product_name: str = ""
    results: list[ToolResult] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    checks: list[str] = Field(
        default_factory=list, description="Problems that the output check found and fixed"
    )
    statement_id: str = ""


class Turn(TypedDict):
    role: Literal["user", "assistant"]
    text: str
