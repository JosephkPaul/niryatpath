"""Makes the search index: cuts every document of an agreement into passages and stores them in one file."""

from __future__ import annotations

import gzip
import re
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from tradecore.documents.eu_law import read_eu_law
from tradecore.documents.sections import Piece, Section, cut
from tradecore.documents.treaty import read_handbook, read_treaty
from tradecore.documents.web_page import read_web_page
from tradecore.library import (
    AGREEMENT,
    Document,
    DocumentPassage,
    Part,
    PassageIndex,
    fingerprint,
    index_path,
    load_documents,
    load_index,
    path_of,
)
from tradecore.sources import verify, write_file

_LONGEST_NAME = 60


def build(
    shared: Path, agreement: str = AGREEMENT, report: Callable[[Document, int], None] = lambda *_: None
) -> int:
    """Read all downloaded documents and write the index. Returns the number of passages.

    Documents that did not change since the last time are not read again. ``report`` receives every document and the
    number of its passages.
    """
    old = load_index(shared, agreement) or PassageIndex(made_from={}, passages=[])
    new = PassageIndex(made_from={}, passages=[])
    for document in load_documents(agreement):
        path = path_of(document, shared)
        if not document.is_searched or not path.is_file():
            continue
        made_from = fingerprint(document)
        if old.made_from.get(document.id) == made_from:
            passages = [passage for passage in old.passages if passage.document_id == document.id]
        else:
            verify(document, path.read_bytes())
            passages = read_passages(document, path)
        new.made_from[document.id] = made_from
        new.passages += passages
        report(document, len(passages))
    content = gzip.compress(new.model_dump_json().encode(), compresslevel=6, mtime=0)
    write_file(index_path(shared, agreement), content)
    return len(new.passages)


def read_passages(document: Document, path: Path) -> list[DocumentPassage]:
    """The passages of all parts that the list of documents names."""
    sections = list(_sections(document, path))
    for part in document.parts:
        if not any(part.covers(section.name, section.part) for section in sections):
            raise ValueError(f"{document.id} has no {part.name!r}. Correct the list of documents.")
    found: list[tuple[Section, Piece, Document | Part]] = []
    for section in sections:
        covering = [part for part in document.parts if part.covers(section.name, section.part)]
        if covering or not document.parts:
            subject = covering[0] if covering else document
            found += [(section, piece, subject) for piece in cut(section)]
    totals = Counter(_slug(section.name) for section, _, _ in found)
    counts: Counter[str] = Counter()
    passages: list[DocumentPassage] = []
    for section, piece, subject in found:
        slug = _slug(section.name)
        counts[slug] += 1
        number = f"/{counts[slug]}" if totals[slug] > 1 else ""
        passages.append(
            DocumentPassage(
                id=f"{document.id}/{slug}{number}",
                document_id=document.id,
                place=f"{section.name}, page {piece.page}" if piece.page else section.name,
                heading=piece.heading,
                text=piece.text,
                topics=subject.topics or document.topics,
                hs=subject.hs or document.hs,
                page=piece.page,
                anchor=section.anchor,
            )
        )
    return passages


def _sections(document: Document, path: Path) -> Iterator[Section]:
    pages = [page for first, last in document.pages for page in range(first, last + 1)]
    match document.reader:
        case "treaty":
            yield from read_treaty(path, pages)
        case "handbook":
            yield from read_handbook(path, pages)
        case "eu-law":
            yield from read_eu_law(path, document.parts)
        case "web-page":
            yield from read_web_page(path, document.title)


def _slug(name: str) -> str:
    """ "Annex 3-A, Note 7" becomes "annex-3-a-note-7"."""
    return re.sub(r"[^a-z0-9.]+", "-", name.lower())[:_LONGEST_NAME].strip("-.")
