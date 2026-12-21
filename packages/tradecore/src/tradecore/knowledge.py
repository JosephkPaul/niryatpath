"""Loads the curated notes in ``data/knowledge`` and splits them into passages for retrieval.

Every note is written as questions and short answers. One question with its answer is one passage: it is
small enough to embed well, and complete enough to quote. This beats fixed-size chunks, which cut answers
in half and separate a rule from its article number.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from datetime import date
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from tradecore.compliance import SourceRef, load_requirements
from tradecore.reference import data_dir


class Note(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    title: str
    topics: list[str]
    hs: list[str]
    confidence: str = Field(pattern="^(official|mixed|secondary)$")
    verified_on: date
    sources: list[SourceRef]
    body: str


class Passage(BaseModel):
    """The unit that is embedded, retrieved and cited."""

    model_config = ConfigDict(frozen=True)
    id: str
    note_id: str
    title: str
    heading: str
    text: str
    topics: list[str]
    hs: list[str]
    confidence: str
    sources: list[SourceRef]

    @property
    def embedding_text(self) -> str:
        """The title gives the model context that the answer alone does not carry."""
        return f"{self.title}. {self.heading}\n{self.text}"

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.embedding_text.encode()).hexdigest()


def parse_note(text: str) -> Note:
    match = re.match(r"^---\n(?P<meta>.+?)\n---\n(?P<body>.+)$", text, re.DOTALL)
    if match is None:
        raise ValueError("A note needs YAML front matter between two '---' lines.")
    return Note(**yaml.safe_load(match["meta"]), body=match["body"].strip())


def split_note(note: Note) -> Iterator[Passage]:
    sections = re.split(r"^## (.+)$", note.body, flags=re.MULTILINE)
    for number, (heading, text) in enumerate(zip(sections[1::2], sections[2::2], strict=True), start=1):
        yield Passage(
            id=f"{note.id}#{number}",
            note_id=note.id,
            title=note.title,
            heading=heading.strip(),
            text=re.sub(r"\s*\n\s*", " ", text.strip()),
            topics=note.topics,
            hs=note.hs,
            confidence=note.confidence,
            sources=note.sources,
        )


def _compliance_passages() -> Iterator[Passage]:
    """The checklist is also searchable, so the assistant and the checklist can never disagree."""
    for rule in load_requirements():
        since = f" Applies from {rule.applies_from:%d %B %Y}." if rule.applies_from else ""
        yield Passage(
            id=f"rule-{rule.id}#1",
            note_id=f"rule-{rule.id}",
            title=rule.title,
            heading=f"What does the EU require: {rule.title.lower()}?",
            text=f"{rule.summary}{since} Proof: {', '.join(rule.evidence)}. ({rule.source.label})",
            topics=["compliance"],
            hs=rule.hs,
            confidence="official",
            sources=[rule.source],
        )


def load_notes(folder: Path | None = None) -> list[Note]:
    folder = folder or data_dir() / "knowledge"
    return [parse_note(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.md"))]


@cache
def load_passages() -> tuple[Passage, ...]:
    return (*(p for note in load_notes() for p in split_note(note)), *_compliance_passages())
