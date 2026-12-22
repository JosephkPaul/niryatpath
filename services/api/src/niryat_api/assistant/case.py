"""The case: everything the assistant knows about one export.

People describe an export in a few words, by voice, with a tap or with a document. Each of them adds facts to the same
case, so nobody has to fill in a form, and the assistant only asks for a fact that would change its answer.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from niryat_api.language import Text

Topic = Literal[
    "overview", "duty", "origin", "requirements", "market", "cost", "statement", "plan", "general"
]
Verdict = Literal["", "QUALIFIES", "NEEDS_REVIEW", "DOES_NOT_QUALIFY"]
Source = Literal["said", "tapped", "shown", "found", "assumed"]


class Material(BaseModel):
    """Something the product is made from."""

    name: str = Field(max_length=200, description="In plain English words, for example 'cotton yarn'")
    hs_code: str = Field(default="", pattern=r"^(\d{4,10})?$")
    origin: Literal["india", "eu", "other", "unknown"] = "unknown"
    country: str = Field(default="", pattern=r"^([A-Z]{2})?$", description="ISO code, if the user named one")
    share_pct: float | None = Field(
        default=None, ge=0, le=100, description="Its share of the ex-works price of the product"
    )


class CaseFacts(BaseModel):
    """What one message, one tap or one document adds. An empty field means: nothing said about it."""

    product: str = Field(default="", max_length=200, description="In plain English words")
    hs_code: str = Field(default="", pattern=r"^(\d{6,10})?$")
    destination: str = Field(default="", pattern=r"^([A-Z]{2})?$", description="ISO code of the EU country")
    value_eur: float | None = Field(default=None, gt=0, le=1e9, description="Value of the shipment")
    net_weight_kg: float | None = Field(default=None, gt=0)

    materials: list[Material] = Field(default_factory=list, max_length=60)
    all_indian: bool | None = Field(default=None, description="False if any material comes from abroad")
    foreign_share_pct: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="All foreign materials together, as a share of the ex-works price. After a tap it is the highest"
        " share that the answer allows, so that a check with it stays on the safe side.",
    )
    operations: list[str] | None = Field(
        default=None,
        max_length=60,
        description="Production steps done in India (codes of data/reference/operations.json). An empty list means: none",
    )
    wholly_obtained: bool | None = Field(default=None, description="Grown, caught, farmed or mined in India")
    rule_id: str = Field(default="", max_length=200, description="If the product has several origin rules")

    business_name: str = Field(default="", max_length=200)
    business_address: str = Field(default="", max_length=400)
    iec: str = Field(default="", pattern=r"^([A-Z0-9]{10})?$")
    importer_name: str = Field(default="", max_length=200)
    importer_address: str = Field(default="", max_length=400)
    invoice_number: str = Field(default="", max_length=60)
    invoice_date: date | None = None
    place: str = Field(default="", max_length=100)

    unsure: list[str] = Field(
        default_factory=list,
        description="Questions that the user could not answer. They are not asked again.",
    )


class Case(CaseFacts):
    """All facts so far, with a note where each one comes from."""

    product_name: Text = Text(en="")
    known_from: dict[str, Source] = Field(
        default_factory=dict,
        description="For each filled field: said, tapped, shown in a document, found by us, or assumed",
    )
    verdict: Verdict = Field(default="", description="Result of the last origin check with these facts")
    criterion: Literal["", "WO", "PSR"] = ""


class Choice(BaseModel):
    """An answer that the user can give with one tap."""

    label: Text
    facts: CaseFacts = CaseFacts()


class NextQuestion(BaseModel):
    """The one fact that would change the answer most. People can also answer in their own words or with a document."""

    id: str
    text: Text
    why: Text = Text(en="")
    choices: list[Choice] = Field(default_factory=list, max_length=4)


class Suggestion(BaseModel):
    """Something the assistant offers to do next: a new message about ``topic``, or a page of the app."""

    label: Text
    topic: Topic | None = None
    link: str = ""


class Step(BaseModel):
    """One visible piece of work, for example "Found your product: cotton T-shirts (HS 6109 10)"."""

    id: str
    state: Literal["active", "done", "failed"]
    text: Text
