"""What the app hears and reads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from niryat_api.assistant.case import CaseFacts
from niryat_api.language import Language, Text


class Abilities(BaseModel):
    """What this installation can do, so that the web app never shows a button that does not work."""

    voice: bool = Field(description="Speech can be written down")
    photos: bool = Field(description="Photos and scans can be read, also handwriting")
    documents: bool = Field(description="PDF files with real text can be read")
    model: bool = Field(description="A language model writes the answers")


class Heard(BaseModel):
    text: str
    language: Language


DocumentKind = Literal[
    "invoice", "packing_list", "order", "certificate", "bill_of_materials", "product_photo", "note", "other"
]


class DocumentReading(BaseModel):
    """The facts in a document or a photo. Nothing of the file itself is kept."""

    kind: DocumentKind
    title: Text = Field(description="One line for the user, for example 'Invoice INV-7 for Müller GmbH'")
    text: str = Field(default="", description="The text in the document, for the user to compare")
    is_handwritten: bool = False
    facts: CaseFacts
    to_confirm: list[str] = Field(
        default_factory=list,
        description="Names of the facts that a person should check, because they were hard to read",
    )
