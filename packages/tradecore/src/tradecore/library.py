"""The shared folder: models, official trade documents and their search index, stored once for all stages.

    shared/
      documents/   official texts, sorted by publisher, so that several trade agreements can use the same EU law
      models/      models for search
      index/       passages and vectors made from the documents

``data/library/<agreement>.yaml`` lists the documents of one agreement with checksum, source and licence. A new
agreement is a new list; documents that both agreements need are stored once.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import zlib
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from tradecore.reference import data_dir

AGREEMENT = "india-eu"
#: Raise this number when a reader or the cutting changes: then all passages are made again.
READER_VERSION = 7

#: "Articles 5-30" or "Annex 3-A, Notes 5-8".
_RANGE = re.compile(r"^(.*\w)s (\d[\d.]*)-(\d[\d.]*)$")


class Part(BaseModel):
    """A part of a document that can be cited, with the subjects it is about."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: "Chapter 3", "Annex XVII", "Article 43", "Articles 5-30", or "Articles" for all of them.
    name: str
    #: Only the part of an annex behind this heading, or in front of that one.
    after: str = ""
    before: str = ""
    #: Only those rows of a table that contain these words, such as "India (IN)".
    rows: str = ""
    #: Columns of this table that print a value once for several rows, in the middle of them.
    shared_columns: list[str] = Field(default_factory=list)
    #: The annex is a table with numbered entries, and people cite the entry.
    has_entries: bool = False
    #: Found only by a question that names it. For lists of codes and rules that the app reads from ``data/reference``.
    only_if_named: bool = False
    #: If empty, those of the document.
    topics: list[str] = Field(default_factory=list)
    hs: list[str] = Field(default_factory=list)

    def covers(self, name: str, group: str) -> bool:
        """Whether an article belongs to this part. ``group`` is the chapter or annex that it stands in."""
        if self.name in (name, group):
            return True
        several = _RANGE.match(self.name)
        if several is None or not name.startswith(f"{several[1]} "):
            return False
        number = name.removeprefix(f"{several[1]} ")
        return _number(several[2]) <= _number(number) <= _number(several[3])


def _number(text: str) -> tuple[int, ...]:
    """ "3.16" comes after "3.4", and "5a" is counted with "5"."""
    return tuple(int(digits) for digits in re.findall(r"\d+", text))


class Document(BaseModel):
    """One official document and where our copy lives."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    #: Under which heading people look for it.
    kind: Literal["agreement", "eu-law", "guidance", "india", "table"]
    #: The publisher's own number, such as "02023R0956-20251020" for an EU law. It can be used in the addresses.
    number: str = ""
    title: str
    short_title: str = Field(description="For a citation, such as 'India-EU agreement' or 'CBAM Regulation'")
    publisher: str
    #: The official page for people. "{page}" or "{anchor}" is replaced by the place that is cited.
    url: str
    #: Where the file can be downloaded, and in which format, if that is not the page for people.
    download: str = ""
    accept: str = "*/*"
    #: Path below ``shared/documents``. Empty if the publisher refuses automated downloads: then we only link.
    file: str = ""
    sha256: str = ""
    #: Day of the text, such as "2026-08-29" for a consolidated law.
    version: str
    licence: str
    #: False: the publisher wants to be asked first. Then the text is neither searched nor shown, only linked.
    may_be_shown: bool = True
    #: A few words for its name, if not all of it applies today, such as "not in force yet".
    state: str = ""
    #: What a reader has to know about this text, for example that a newer one exists.
    note: str = ""
    topics: list[str] = Field(default_factory=list)
    hs: list[str] = Field(default_factory=lambda: ["*"])
    #: How to read it. None: it is not searched, only linked or used for the tables in ``data/reference``.
    reader: Literal["treaty", "handbook", "eu-law", "web-page"] | None = None
    #: First and last page of every stretch of a PDF file that is read.
    pages: list[tuple[int, int]] = Field(default_factory=list)
    #: What is searched. Without parts, everything that the reader finds.
    parts: list[Part] = Field(default_factory=list)

    @field_validator("parts", mode="before")
    @classmethod
    def _names_alone(cls, parts: list[Any]) -> list[Any]:
        """Most parts need no more than a name, so the list may say "Articles" instead of {name: Articles}."""
        return [{"name": part} if isinstance(part, str) else part for part in parts]

    @property
    def name(self) -> str:
        """For a list of all documents. The parts of an agreement share one short title, so their content names them."""
        part = self.title.partition(": ")[2] if self.kind == "agreement" else ""
        return part[:1].upper() + part[1:] if part else self.short_title

    @property
    def is_searched(self) -> bool:
        return self.reader is not None and self.may_be_shown

    def link(self, page: int | None = None, anchor: str = "") -> str:
        """The official address, opened at the cited place if we know it."""
        address, _, place = self.url.partition("#")
        place = place.replace("{page}", str(page or "")).replace("{anchor}", anchor)
        return f"{address}#{place}" if place and not place.endswith("=") else address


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


class PassageIndex(BaseModel):
    """What ``tradecore library build`` writes."""

    #: What the passages of each document were made from.
    made_from: dict[str, str]
    passages: list[DocumentPassage]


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
    content = yaml.safe_load((data_dir() / "library" / f"{agreement}.yaml").read_text(encoding="utf-8"))
    documents = tuple(Document.model_validate(_fill_in_number(entry)) for entry in content["documents"])
    if len({document.id for document in documents}) < len(documents):
        raise ValueError(f"Two documents of {agreement} have the same id.")
    return documents


def _fill_in_number(entry: dict[str, Any]) -> dict[str, Any]:
    number = entry.get("number", "")
    return {
        name: value.replace("{number}", number) if isinstance(value, str) else value
        for name, value in entry.items()
    }


def path_of(document: Document, shared: Path) -> Path:
    return shared / "documents" / document.file


def copy_of(document: Document, shared: Path) -> Path | None:
    """Our copy, if there is one and its publisher lets us show it."""
    path = path_of(document, shared)
    return path if document.file and document.may_be_shown and path.is_file() else None


def index_path(shared: Path, agreement: str = AGREEMENT) -> Path:
    return shared / "index" / f"passages-{agreement}.json.gz"


def fingerprint(document: Document) -> str:
    """Changes with everything that decides about the passages: the file, how we read it and which parts."""
    made_from = document.model_dump(include={"sha256", "reader", "pages", "parts", "topics", "hs"})
    return hashlib.sha256(json.dumps([READER_VERSION, made_from]).encode()).hexdigest()


def load_index(shared: Path, agreement: str = AGREEMENT) -> PassageIndex | None:
    """The index as it was written, or None if it is missing or damaged."""
    try:
        content = gzip.decompress(index_path(shared, agreement).read_bytes())
        return PassageIndex.model_validate_json(content)
    except (OSError, EOFError, zlib.error, ValidationError):
        return None


def load_document_passages(shared: Path, agreement: str = AGREEMENT) -> tuple[DocumentPassage, ...]:
    """The passages of all documents, from the index that ``tradecore library build`` wrote. Empty without an index.

    Passages of a document that has changed since then are left out: a wrong place is worse than none.
    """
    index = load_index(shared, agreement)
    if index is None:
        return ()
    current = {
        document.id
        for document in load_documents(agreement)
        if document.is_searched and index.made_from.get(document.id) == fingerprint(document)
    }
    return tuple(passage for passage in index.passages if passage.document_id in current)


def why_not_searchable(shared: Path, agreement: str = AGREEMENT) -> dict[str, str]:
    """The documents that search cannot use, each with the reason. Empty if everything is ready."""
    index = load_index(shared, agreement)
    reasons: dict[str, str] = {}
    for document in load_documents(agreement):
        if not document.is_searched or (index and index.made_from.get(document.id) == fingerprint(document)):
            continue
        if not path_of(document, shared).is_file():
            reasons[document.id] = "not downloaded, run: tradecore library fetch"
        elif index and document.id in index.made_from:
            reasons[document.id] = "changed since it was indexed, run: tradecore library build"
        else:
            reasons[document.id] = "not indexed yet, run: tradecore library build"
    return reasons
