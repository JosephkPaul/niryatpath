"""Data that flows through the assistant."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, computed_field

Topic = Literal["duty", "origin", "requirements", "market", "statement", "general"]
Language = Literal["en", "hi"]


class Fact(BaseModel):
    """A checked value. Every number in an answer has to come from a fact or from a cited note."""

    label: str
    value: str
    label_hi: str = ""
    value_hi: str = Field(default="", description="Only if the value contains words")


_TITLES_HI = {
    "duty_savings": "EU शुल्क: आज और समझौते के तहत",
    "origin_rule": "मूल का नियम",
    "check_origin": "मूल की जाँच",
    "eu_requirements": "इस उत्पाद के लिए EU के नियम",
    "market_position": "EU का बाज़ार",
    "best_opportunities": "सबसे अच्छे अवसर",
    "landed_cost": "खरीदार की कुल लागत",
}


class ToolResult(BaseModel):
    """What a tool returns: short facts for the model and the reader, complete data for programs."""

    tool: str
    title: str
    summary: str = Field(default="", description="The result in one sentence")
    summary_hi: str = ""
    facts: list[Fact]
    link: str = Field(default="", description="Page of the web app with the full result")
    data: dict[str, Any] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def title_hi(self) -> str:
        return _TITLES_HI.get(self.tool, self.title)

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


class Reading(BaseModel):
    """What a language model understands from a question. Every field is required, because small models tend to skip
    optional ones."""

    product: str = Field(
        description="The good that the user sells, in 1 to 5 plain English words, or an empty text if none is named"
    )
    topics: list[Topic] = Field(
        min_length=1,
        description=(
            "duty: EU customs duty, savings, prices. origin: does a product count as Indian, foreign materials."
            " requirements: EU certificates, labels, safety, chemicals, carbon, forests. market: demand, competitors,"
            " which products to export. statement: the user asks you to prepare a Statement on Origin document."
            " general: everything else about the agreement or exporting."
        ),
    )
    searches: list[str] = Field(description="1 to 3 short English search queries for the knowledge base")
    off_topic: bool = Field(
        description="True if the question has nothing to do with trade, exporting or this app"
    )


class Plan(BaseModel):
    """What a question needs. A model or simple rules fill it in, and code acts on it."""

    topics: list[Topic] = Field(default=["general"])
    product: str = ""
    hs_code: str = ""
    shipment_value_eur: float | None = None
    net_weight_kg: float | None = None
    searches: list[str] = Field(default_factory=list)
    off_topic: bool = False
    statement: StatementDetails = Field(default_factory=StatementDetails)


class AnswerDetails(BaseModel):
    """Everything that the user interface shows next to the text of an answer."""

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


class Answer(AnswerDetails):
    """The checked result of one question."""

    text: str


class Turn(TypedDict):
    role: Literal["user", "assistant"]
    text: str
