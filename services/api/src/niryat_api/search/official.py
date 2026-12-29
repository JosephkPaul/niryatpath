"""Puts the agreement, the EU laws and our own guides beside the PDFs of the users, so that one question can search all of
them (edge/).
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Sequence
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

import structlog
from sqlalchemy import func, select, text
from tradecore.knowledge import load_notes, split_note
from tradecore.library import Document, DocumentPassage

from niryat_api.database.models import DataRelease
from niryat_api.database.session import Database
from niryat_api.search.embedding import Embedder
from niryat_api.search.postgres import _copy, _literal

log = structlog.get_logger()
RELEASE = "official-texts"
#: Sentences in which the assistant on the laptop speaks about itself. In a text that somebody cites they make no sense.
_ABOUT_ITSELF = re.compile(r"(?:^|(?<=[.!?] ))(?:I|Tell me)\b[^.!?]*[.!?] ?")


def load_guides() -> tuple[list[Document], list[DocumentPassage]]:
    """Our notes in ``data/knowledge``, for questions that no law answers, such as how to begin or how to find a buyer.

    The laws answer in the words of lawyers and only what is a rule. The name says that a guide is ours and when we checked
    it, and its address is the page that it was checked against.
    """
    documents, passages = [], []
    for note in load_notes():
        guide = Document(
            id=f"guide-{note.id}",
            kind="guidance",
            title=note.title,
            short_title=f"NiryatPath guide: {note.title}",
            publisher="NiryatPath",
            url=note.sources[0].url,
            version=note.verified_on.isoformat(),
            licence="our own words",
            state=f"checked on {note.verified_on.day} {note.verified_on:%B %Y}",
        )
        documents.append(guide)
        passages += [
            DocumentPassage(
                id=f"{guide.id}/{number}",
                document_id=guide.id,
                place="",
                heading=part.heading,
                text=_ABOUT_ITSELF.sub("", part.text).strip(),
                topics=part.topics,
                hs=part.hs,
            )
            for number, part in enumerate(split_note(note), start=1)
        ]
    return documents, passages


def _id(document: Document) -> UUID:
    return uuid5(NAMESPACE_URL, f"niryat:{document.id}")


def _name(document: Document) -> str:
    """The parts of an agreement share one short title, and each has its own page 1. So the part is named too.

    The writer of the answers knows nothing else about a text. So the name also says how old it is, or that it does not apply yet.
    """
    parts = dict.fromkeys((document.short_title, document.name))
    day = date.fromisoformat(document.version)
    state = document.state or f"text of {day.day} {day:%B %Y}"
    return f"{': '.join(parts)[:150]} ({state})"


def meaning_of(document: Document, passage: DocumentPassage) -> str:
    """The same form as for the PDFs of the users (embedPassages in edge/src/models.ts)."""
    return f"title: {document.short_title}. {passage.heading} | text: {passage.text}"


async def name_official(database: Database, documents: Sequence[Document]) -> int:
    """Brings the names of the loaded texts up to date. That needs no model, so every release does it."""
    async with database.session() as session:
        rows = await session.execute(text("SELECT id, name FROM files WHERE owner_id IS NULL"))
        loaded = {UUID(str(row.id)): str(row.name) for row in rows}
        names = {_id(document): _name(document) for document in documents}
        new = [
            {"id": id_, "name": names[id_]} for id_, name in loaded.items() if names.get(id_, name) != name
        ]
        if new:
            await session.execute(text("UPDATE files SET name = :name WHERE id = :id"), new)
    return len(new)


async def load_official(
    database: Database, embedder: Embedder, documents: Sequence[Document], passages: Sequence[DocumentPassage]
) -> bool:
    """Replaces all official texts in one transaction. Returns False if nothing has changed."""
    by_id = {document.id: document for document in documents}
    used = [by_id[id_] for id_ in dict.fromkeys(passage.document_id for passage in passages)]
    meanings = [meaning_of(by_id[passage.document_id], passage) for passage in passages]
    links = [by_id[passage.document_id].link(passage.page, passage.anchor) for passage in passages]
    version = hashlib.sha256("\x00".join([embedder.name, *meanings, *links]).encode()).hexdigest()
    async with database.session() as session:
        current = await session.get(DataRelease, RELEASE)
        if current and current.version == version:
            return False
    log.info("official_texts", documents=len(used), passages=len(passages), model=embedder.name)
    # This takes minutes, so it happens before the transaction and not inside it.
    vectors = await asyncio.to_thread(embedder.documents, meanings)
    pages: dict[str, int] = {}
    for passage in passages:
        pages[passage.document_id] = max(pages.get(passage.document_id, 1), passage.page or 1)
    async with database.session() as session:
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(RELEASE))))
        await session.execute(text("DELETE FROM files WHERE owner_id IS NULL"))
        await _copy(
            session,
            "files (id, name, bytes, pages, status, url)",
            ((_id(d), _name(d), 0, pages[d.id], "ready", d.link().partition("#")[0]) for d in used),
        )
        await _copy(
            session,
            "file_passages (file_id, position, page, place, heading, text, meaning)",
            (
                (
                    _id(by_id[passage.document_id]),
                    position,
                    passage.page or 0,
                    "".join(link.partition("#")[1:]),
                    passage.heading[:200],
                    passage.text,
                    _literal(vector),
                )
                for position, (passage, link, vector) in enumerate(zip(passages, links, vectors, strict=True))
            ),
        )
        await session.merge(DataRelease(name=RELEASE, version=version, rows=len(passages)))
        await session.execute(text("ANALYZE file_passages"))
    return True
