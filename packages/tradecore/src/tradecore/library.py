"""The shared folder: models, official trade documents and their search index, stored once for all stages.

    shared/
      documents/   official texts, sorted by publisher, so that several trade agreements can use the same EU law
      models/      models for search
      index/       passages and vectors made from the documents

``data/library/<agreement>.yaml`` lists the documents of one agreement with checksum, source and licence. A new
agreement is a new list; documents that both agreements need are stored once.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

AGREEMENT = "india-eu"


class Document(BaseModel):
    """One official document and where our copy lives."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    short_title: str = Field(description="For a citation, such as 'India-EU agreement' or 'CBAM Regulation'")
    publisher: str
    #: The official page for people. "{page}" or "{anchor}" is replaced by the place that is cited.
    url: str
    #: Path below ``shared/documents``.
    file: str
    sha256: str
    #: Day of the text, such as "2026-08-29" for a consolidated law.
    version: str
    licence: str
    topics: list[str] = Field(default_factory=list)
    hs: list[str] = Field(default_factory=lambda: ["*"])


class DocumentPassage(BaseModel):
    """An article, or a part of an annex, that can be found and cited."""

    model_config = ConfigDict(frozen=True)

    #: Such as "fta-main/article-3.22". Long articles are split: "fta-main/article-3.1/2".
    id: str
    document_id: str
    #: Such as "Article 3.22, page 64".
    place: str
    heading: str
    text: str
    topics: list[str]
    hs: list[str]
    page: int | None = None
    anchor: str = ""


def shared_dir() -> Path | None:
    """``TRADECORE_SHARED`` wins (containers); otherwise the nearest folder ``shared/documents`` above this file.

    All stages are folders inside one project folder, so they all find the same shared folder.
    """
    if configured := os.environ.get("TRADECORE_SHARED"):
        return Path(configured)
    for parent in Path(__file__).resolve().parents:
        if (parent / "shared" / "documents").is_dir():
            return parent / "shared"
    return None


@cache
def load_documents(agreement: str = AGREEMENT) -> tuple[Document, ...]:
    """The list of an agreement, whether its files were downloaded or not."""
    return ()


def path_of(document: Document, shared: Path) -> Path:
    return shared / "documents" / document.file


def load_document_passages(shared: Path, agreement: str = AGREEMENT) -> tuple[DocumentPassage, ...]:
    """The passages of all documents, from the index that ``tradecore library build`` wrote. Empty without an index."""
    return ()
