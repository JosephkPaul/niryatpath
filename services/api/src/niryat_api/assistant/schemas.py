"""Data that flows through the assistant."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, computed_field

from niryat_api.assistant.case import Case, CaseFacts, NextQuestion, Step, Suggestion, Topic
from niryat_api.domain.statements import StatementContent
from niryat_api.language import Language

__all__ = ["Language", "Topic"]


class Fact(BaseModel):
    """A checked value. Every number in an answer has to come from a fact or from a cited note."""

    label: str
    value: str
    label_hi: str = ""
    value_hi: str = Field(default="", description="Only if the value contains words")
    label_ta: str = ""
    value_ta: str = Field(default="", description="Only if the value contains words")


_TITLES_HI = {
    "duty_savings": "EU शुल्क: आज और समझौते के तहत",
    "origin_rule": "मूल का नियम",
    "check_origin": "मूल की जाँच",
    "eu_requirements": "इस उत्पाद के लिए EU के नियम",
    "market_position": "EU का बाज़ार",
    "best_opportunities": "सबसे अच्छे अवसर",
    "landed_cost": "खरीदार की कुल लागत",
    "service_offer": "समझौते के तहत सेवाएँ",
}
_TITLES_TA = {
    "duty_savings": "EU சுங்க வரி: இன்றும் ஒப்பந்தத்தின் கீழும்",
    "origin_rule": "தோற்ற விதி",
    "check_origin": "தோற்றச் சோதனை",
    "eu_requirements": "இந்தப் பொருளுக்கான EU விதிகள்",
    "market_position": "EU சந்தை",
    "best_opportunities": "சிறந்த வாய்ப்புகள்",
    "landed_cost": "வாங்குபவரின் மொத்தச் செலவு",
    "service_offer": "ஒப்பந்தத்தின் கீழ் சேவைகள்",
}


class ToolResult(BaseModel):
    """What a tool returns: short facts for the model and the reader, complete data for programs."""

    tool: str
    title: str
    summary: str = Field(default="", description="The result in one sentence")
    summary_hi: str = ""
    summary_ta: str = ""
    facts: list[Fact]
    link: str = Field(default="", description="Page of the web app with the full result")
    data: dict[str, Any] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def title_hi(self) -> str:
        return _TITLES_HI.get(self.tool, self.title)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def title_ta(self) -> str:
        return _TITLES_TA.get(self.tool, self.title)

    def as_text(self) -> str:
        lines = [self.title, self.summary, *(f"- {fact.label}: {fact.value}" for fact in self.facts)]
        return "\n".join(line for line in lines if line)


class Source(BaseModel):
    """A passage that an answer can cite as [number]: one of our notes, or the official text itself."""

    number: int
    passage_id: str
    title: str
    heading: str
    text: str
    confidence: str
    url: str
    publisher: str
    kind: Literal["note", "law"] = "note"
    place: str = Field(
        default="", description="Where it stands in the document, such as 'Article 3.22, page 64'"
    )
    file_url: str = Field(default="", description="Our copy of the document, opened at the right place")
    version: str = Field(
        default="", description="Which text this is, such as one that was proposed for signature"
    )


class ReadMaterial(BaseModel):
    name: str = Field(description="in English")
    country: str = Field(description="ISO code, or empty")


class Reading(BaseModel):
    """What a language model understands from a message. Every field is required, because small models tend to skip
    optional ones. Field names are short, because every token takes time on a laptop."""

    product: str
    topics: list[Topic] = Field(min_length=1, max_length=4)
    buyer_country: str = Field(description="ISO code, or empty")
    amount: float
    currency: Literal["EUR", "INR", "USD", ""]
    weight_kg: float
    materials: list[ReadMaterial] = Field(max_length=6)
    all_indian: bool
    searches: list[str] = Field(max_length=2)
    off_topic: bool


class Plan(BaseModel):
    """What a message says and asks for. A model or simple rules fill it in, and code acts on it."""

    topics: list[Topic] = Field(default=["general"])
    facts: CaseFacts = Field(default_factory=CaseFacts)
    searches: list[str] = Field(default_factory=list)
    off_topic: bool = False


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
    draft: StatementContent | None = Field(
        default=None, description="With the outcome 'approval': the statement that waits for a yes or a no"
    )
    case: Case | None = None
    steps: list[Step] = Field(default_factory=list, description="What the assistant did, in order")
    question: NextQuestion | None = Field(default=None, description="What it needs to know next")
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=3)


class Answer(AnswerDetails):
    """The checked result of one question."""

    text: str


class Turn(TypedDict):
    role: Literal["user", "assistant"]
    text: str
