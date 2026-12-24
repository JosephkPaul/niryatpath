"""Search in the full text of the agreement, the EU laws and the guidance pages.

Exporters ask in everyday words, and laws are written in other ones. Our notes stand between the two: they answer in
plain words and name the articles that they were written from. So candidates come from three sides: the places that the
question names, the places behind the best note, and a search over all passages by words and by meaning.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from itertools import zip_longest
from pathlib import Path

import numpy as np
from tradecore.hs import digits, matches_any
from tradecore.library import Document, DocumentPassage
from tradecore.sources import write_file

from niryat_api.database.models import KnowledgePassage
from niryat_api.search.citations import CitationReader, Cited
from niryat_api.search.embedding import Embedder, Matrix
from niryat_api.search.excerpt import best_part
from niryat_api.search.lexical import Bm25
from niryat_api.search.rerank import Reranker
from niryat_api.search.sources import Candidate, fuse
from niryat_api.search.text import tokenize

#: Candidates from the search over everything, from the law behind the best note, and from every place that it names.
_FROM_ALL, _FROM_THE_LAW, _FROM_A_PLACE = 6, 4, 3
#: Passages of a named article that the re-ranker reads. An annex can have a hundred.
_NAMED = 8
#: How much less a passage may count than the note that leads to it. The note names its article in the answer, or only
#: as one of its sources, or it names no more than the law. All numbers here were chosen with the questions of
#: evals/library.yaml that are not marked as "test".
_LESS_THAN_NOTE = (2.0, 3.0, 5.0)
_OTHER_PRODUCT = 3.0


@dataclass(frozen=True, slots=True)
class LawHit:
    passage: DocumentPassage
    document: Document
    relevance: float | None = None
    #: The question names this place.
    is_named: bool = False
    #: The best note was written from this place, so the note says the same in plain words.
    is_behind_note: bool = False
    #: The part of the passage that shares most words with the question.
    excerpt: str = ""
    #: Opens our own copy at this place. Empty if we have none.
    copy_url: str = ""

    @property
    def is_a_match(self) -> bool:
        """A place that does not fit is worse than none. With the "dev" questions, 3 of 4 places above 0 were right,
        and 1 of 4 places below."""
        return self.is_named or self.relevance is None or self.relevance >= 0

    @property
    def url(self) -> str:
        address: str = self.document.link(self.passage.page, self.passage.anchor)
        return address


@dataclass(frozen=True, slots=True)
class _Links:
    """The passages behind a note, from the closest to the widest."""

    in_text: tuple[int, ...]
    in_sources: tuple[int, ...]
    whole_law: tuple[int, ...]


def passage_text(document: Document, passage: DocumentPassage) -> str:
    return f"{document.short_title}. {passage.heading}\n{passage.text}"


class LibraryIndex:
    """The word index and the vectors of all passages, kept in one file beside the documents.

    Making the vectors takes several minutes, so the app never does that itself: ``niryat index-library`` does.
    """

    def __init__(
        self, ids: Sequence[str], bm25: Bm25, matrix: Matrix, embedder: Embedder, version: str
    ) -> None:
        self.version = version
        self._ids = list(ids)
        self._bm25 = bm25
        self._matrix = matrix
        #: One question is compared several times.
        self._vector = lru_cache(maxsize=16)(embedder.query)

    async def corrected(self, query: str) -> str:
        return await asyncio.to_thread(self._bm25.vocabulary.repair, query)

    async def candidates(self, query: str, limit: int) -> list[Candidate]:
        return await asyncio.to_thread(self._search, query, limit)

    def _search(self, query: str, limit: int) -> list[Candidate]:
        lexical = [self._ids[row] for row in self._bm25.search(query, limit)]
        closeness = self._matrix @ self._vector(query)
        dense = [self._ids[row] for row in np.argsort(-closeness, kind="stable")[:limit]]
        return fuse(lexical, dense)

    async def closest(self, query: str, rows: Sequence[int]) -> list[int]:
        """These rows, the ones with the most similar meaning first."""
        if len(rows) < 2:
            return list(rows)
        vector = await asyncio.to_thread(self._vector, query)
        closeness = self._matrix[list(rows)] @ vector
        return [rows[position] for position in np.argsort(-closeness, kind="stable")]


def _index_file(folder: Path, embedder: Embedder) -> Path:
    return folder / f"search-{re.sub(r'[^a-z0-9.]+', '-', embedder.name.lower())}.npz"


def _digest(embedder: Embedder, texts: Sequence[str]) -> str:
    """Changes with a text, with the embedding model and with the rules that split a text into words."""
    rules = files("niryat_api.search").joinpath("text.py").read_text(encoding="utf-8")
    return hashlib.sha256("\x00".join([embedder.name, rules, *texts]).encode()).hexdigest()


def _keys(texts: Sequence[str]) -> list[bytes]:
    return [hashlib.sha256(text.encode()).digest()[:16] for text in texts]


def write_index(folder: Path, embedder: Embedder, texts: Sequence[str]) -> int:
    """Make the file for ``open_index``. Only texts without a vector are embedded. Returns their number."""
    path, keys = _index_file(folder, embedder), _keys(texts)
    known: dict[bytes, Matrix] = {}
    if path.is_file():
        with np.load(path) as old:
            known = {key.tobytes(): row for key, row in zip(old["keys"], old["vectors"], strict=True)}
    missing = [number for number, key in enumerate(keys) if key not in known]
    if missing:
        fresh = embedder.documents([texts[number] for number in missing]).astype(np.float16)
        known |= {keys[number]: row for number, row in zip(missing, fresh, strict=True)}
    words = Bm25(texts).to_arrays()
    temporary = path.with_suffix(".new.npz")
    folder.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        temporary,
        digest=np.array(_digest(embedder, texts)),
        keys=np.frombuffer(b"".join(keys), dtype=np.uint8).reshape(-1, 16),
        vectors=np.stack([known[key] for key in keys]),
        allow_pickle=False,
        **words,
    )
    write_file(path, temporary.read_bytes())
    temporary.unlink()
    return len(missing)


def open_index(
    folder: Path, embedder: Embedder, ids: Sequence[str], texts: Sequence[str]
) -> LibraryIndex | None:
    """None if there is no index, or if it was made from other texts: a wrong place is worse than none."""
    path = _index_file(folder, embedder)
    if not path.is_file():
        return None
    with np.load(path) as file:
        version = str(file["digest"])
        if version != _digest(embedder, texts):
            return None
        return LibraryIndex(
            ids, Bm25.from_arrays(file), file["vectors"].astype(np.float32), embedder, version
        )


class LibrarySearch:
    def __init__(
        self,
        documents: Iterable[Document],
        passages: Sequence[DocumentPassage],
        index: LibraryIndex,
        reranker: Reranker | None = None,
        copies: Set[str] = frozenset(),
    ) -> None:
        """``copies``: the documents that we have a copy of and may show."""
        #: Changes with the texts, so that nobody gets an answer that was saved with other ones.
        self.version = index.version
        self._documents = {document.id: document for document in documents}
        self._passages = passages
        self._row = {passage.id: row for row, passage in enumerate(passages)}
        self._index = index
        self._reranker = reranker
        self._copies = copies
        self._reader = CitationReader(self._documents.values())
        self._links: dict[str, _Links] = {}
        self._by_place: dict[str, list[int]] = defaultdict(list)
        self._by_document: dict[str, list[int]] = defaultdict(list)
        for row, passage in enumerate(passages):
            self._by_place[re.sub(r", page \d+$", "", passage.place).lower()].append(row)
            self._by_document[passage.document_id].append(row)

    def _copy_url(self, passage: DocumentPassage) -> str:
        if passage.document_id not in self._copies:
            return ""
        place = f"page={passage.page}" if passage.page else passage.anchor
        return f"/api/v1/library/{passage.document_id}{f'#{place}' if place else ''}"

    def open_source(self, note: KnowledgePassage) -> tuple[str, str]:
        """The official page and our copy for the first source of a note. Both open at the place that the text of the note
        names, or else at the first place of the source.

        The copy is empty if we have none, or if it is not clear which document is meant.
        """
        if not note.sources:
            return "", ""
        label, url = note.sources[0]["label"], note.sources[0]["url"]
        address, _, place = url.partition("#")
        cited = self._reader.read(label, address)
        if rows := self._at(cited):
            in_text = [row for row in self._links_of(note).in_text if row in rows]
            passage = self._passages[(in_text or rows)[0]]
            return self._documents[passage.document_id].link(passage.page, passage.anchor), self._copy_url(
                passage
            )
        if len(cited.laws) != 1 or not cited.laws <= self._copies:
            return url, ""
        (law,) = cited.laws
        # A link such as "…/en/pdf#page=187" already leads to a chapter. The anchors of other websites are not in our copy.
        return url, f"/api/v1/library/{law}{f'#{place}' if place.startswith('page=') else ''}"

    def _hit(
        self, row: int, relevance: float | None, links: _Links, named: Sequence[int], excerpt: str
    ) -> LawHit:
        passage = self._passages[row]
        return LawHit(
            passage,
            self._documents[passage.document_id],
            relevance,
            is_named=row in named,
            is_behind_note=row in links.in_text or row in links.in_sources,
            excerpt=excerpt,
            copy_url=self._copy_url(passage),
        )

    def _at(self, cited: Cited) -> list[int]:
        """The passages of the places that a text names. "Article 5" alone could stand in any law, so it finds nothing."""
        rows: list[int] = []
        for name in cited.places:
            found = self._by_place.get(name) or self._inside(f"{name},")
            if not found and name.startswith("annex "):
                # "Annex 14-A" consists of its articles, "Article 14-A.1" and so on.
                found = self._inside(f"{name.replace('annex ', 'article ', 1)}.")
            in_law = [row for row in found if self._passages[row].document_id in cited.laws]
            is_only_one = len({self._passages[row].document_id for row in found}) == 1
            rows += in_law or (found if is_only_one and not cited.laws else [])
        return list(dict.fromkeys(rows))

    def _inside(self, start: str) -> list[int]:
        return [row for place, rows in self._by_place.items() if place.startswith(start) for row in rows]

    def _links_of(self, note: KnowledgePassage) -> _Links:
        if note.id not in self._links:
            sources = [self._reader.read(source["label"], source["url"]) for source in note.sources]
            laws = frozenset[str]().union(*(source.laws for source in sources))
            words = self._reader.read(f"{note.heading} {note.text}")
            in_text = self._at(Cited(words.places, words.laws or laws))
            self._links[note.id] = _Links(
                tuple(in_text),
                tuple(
                    row
                    for row in dict.fromkeys(row for source in sources for row in self._at(source))
                    if not self._is_only_if_named(row)
                ),
                tuple(
                    row
                    for law in sorted(laws)
                    for row in self._by_document.get(law, ())
                    if not self._is_only_if_named(row)
                ),
            )
        return self._links[note.id]

    def _is_only_if_named(self, row: int) -> bool:
        passage = self._passages[row]
        parts = self._documents[passage.document_id].parts
        return any(part.only_if_named and part.covers(passage.place.split(",")[0], "") for part in parts)

    def _fit(self, row: int, code: str, *, wants_services: bool) -> float:
        """Prefer rules about the user's product. Lists of services would only disturb somebody who sells goods."""
        passage = self._passages[row]
        if self._is_only_if_named(row):
            return 0.0
        if (passage.topics == ["services"]) != wants_services:
            return 0.4
        if not code or "*" in passage.hs:
            return 1.0
        return 1.4 if matches_any(code, passage.hs) else 0.5

    async def search(
        self,
        query: str,
        *,
        code: str = "",
        note: KnowledgePassage | None = None,
        note_relevance: float | None = None,
        wants_services: bool = False,
        limit: int = 3,
    ) -> list[LawHit]:
        """``note``: the note that answers the question best, with its own relevance."""
        query, product = await self._index.corrected(query), digits(code)
        cited = self._reader.read(query)
        named = (await self._index.closest(query, self._at(cited)))[:_NAMED]
        links = self._links_of(note) if note else _Links((), (), ())
        # The heading of a note is a question too, in words that are closer to the law.
        both = f"{query} {note.heading}" if note else query
        behind_note: list[int] = []
        for rows in (links.in_text, links.in_sources):
            behind_note += (await self._index.closest(both, rows))[:_FROM_A_PLACE]
        scores = {
            self._row[found.id]: found.score
            * self._fit(self._row[found.id], product, wants_services=wants_services)
            for found in await self._index.candidates(query, 50)
        }
        general = sorted((row for row in scores if scores[row]), key=lambda row: -scores[row])[:_FROM_ALL]
        law = (await self._index.closest(both, links.whole_law))[:_FROM_THE_LAW]
        mixed = [row for pair in zip_longest(general, law) for row in pair if row is not None]
        pool = list(dict.fromkeys([*named, *behind_note, *mixed]))
        wanted = set(tokenize(both))
        excerpts = {row: best_part(self._passages[row].text, wanted) for row in pool}
        if not self._reranker or not pool:
            return [self._hit(row, None, links, named, excerpts[row]) for row in pool[:limit]]

        texts = [f"{self._passages[row].heading} {excerpts[row]}" for row in pool]
        direct = dict(zip(pool, await self._reranker.scores(query, texts), strict=True))
        relevance = {row: self._relevance(row, direct[row], links, note_relevance, product) for row in pool}
        # Two opinions are better than one, as for the notes.
        by_model = {row: rank for rank, row in enumerate(sorted(pool, key=lambda row: -relevance[row]))}
        order = {row: rank + 2 * by_model[row] for rank, row in enumerate(pool)}
        # Pages of a named annex that fit equally well stay in the order of reading.
        first = sorted(named, key=lambda row: (-round(relevance[row]), row))
        ranked = first + sorted((row for row in pool if row not in named), key=order.__getitem__)
        return [self._hit(row, relevance[row], links, named, excerpts[row]) for row in ranked[:limit]]

    def _relevance(self, row: int, direct: float, links: _Links, of_note: float | None, code: str) -> float:
        """A model of everyday language finds little in common between a question and the law that answers it. If a note
        answers the question, the article behind the note is relevant too."""
        is_for_others = bool(code) and self._fit(row, code, wants_services=False) < 1
        own = direct - _OTHER_PRODUCT * is_for_others
        if of_note is None:
            return own
        for rows, less in zip(
            (links.in_text, links.in_sources, links.whole_law), _LESS_THAN_NOTE, strict=True
        ):
            if row in rows:
                return max(own, of_note - less + 0.3 * direct)
        return own


def texts_of(documents: Mapping[str, Document], passages: Iterable[DocumentPassage]) -> list[str]:
    return [passage_text(documents[passage.document_id], passage) for passage in passages]
