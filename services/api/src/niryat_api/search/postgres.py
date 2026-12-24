"""Hybrid search inside PostgreSQL, for installations with several API processes or functions.

Every process shares one index, and nothing has to be kept in memory.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import Counter
from collections.abc import Iterable, Sequence
from importlib.resources import files
from typing import Any, Literal

import structlog
from sqlalchemy import column, delete, func, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import DataRelease
from niryat_api.database.session import Database
from niryat_api.search.embedding import Embedder, EmbeddingUnavailable, Matrix
from niryat_api.search.sources import Candidate
from niryat_api.search.spelling import CANDIDATES, SIMILARITY, closest
from niryat_api.search.text import replace_words, tokenize

log = structlog.get_logger()

Kind = Literal["products", "passages"]

#: Created by migration 0002. They hold a copy of other tables in a form made for search.
TABLES = ("search_postings", "search_terms", "search_documents")
#: For each unknown word the most similar known ones. The trigram index makes this fast.
_SPELLING = """
SELECT asked.word, ARRAY(
    SELECT term.word
    FROM search_terms AS term
    WHERE term.kind = '{kind}' AND term.word % asked.word
    ORDER BY similarity(term.word, asked.word) DESC, term.word
    LIMIT :candidates
) AS similar
FROM unnest(CAST(:words AS text[])) AS asked (word)
WHERE NOT EXISTS (SELECT FROM search_terms AS term WHERE term.kind = '{kind}' AND term.word = asked.word)
"""
_HYBRID = files("niryat_api.search").joinpath("hybrid.sql").read_text(encoding="utf-8")


class PostgresSource:
    def __init__(self, database: Database, embedder: Embedder, kind: Kind) -> None:
        self._database = database
        self._embedder = embedder
        self._hybrid = text(_HYBRID.replace("{kind}", kind))
        self._spelling = text(_SPELLING.replace("{kind}", kind))

    async def corrected(self, query: str) -> str:
        async with self._database.session() as session:
            # The default of 0.3 would miss swapped letters: "shirmp" and "shrimp" share few groups of three.
            await session.execute(text(f"SET LOCAL pg_trgm.similarity_threshold = {SIMILARITY}"))
            rows = await session.execute(self._spelling, {"words": tokenize(query), "candidates": CANDIDATES})
            similar = {row.word: row.similar for row in rows}
        return replace_words(
            query, {word: known for word in similar if (known := closest(word, similar[word]))}
        )

    async def candidates(self, query: str, limit: int) -> list[Candidate]:
        try:
            meaning = _literal(await asyncio.to_thread(self._embedder.query, query))
        except EmbeddingUnavailable as error:
            log.warning("search_by_words_only", error=str(error))
            meaning = None
        values = {"words": tokenize(query), "embedding": meaning, "limit": limit}
        async with self._database.session() as session:
            # The index looks at this many neighbours. More than the limit gives a better recall.
            await session.execute(text("SET LOCAL hnsw.ef_search = 200"))
            rows = await session.execute(self._hybrid, values)
            return [Candidate(row.id, row.score, row.lexical_rank, row.dense_rank) for row in rows]


def _literal(vector: Matrix) -> str:
    """The text form that pgvector reads."""
    return "[" + ",".join(f"{value:.6f}" for value in vector) + "]"


async def _copy(session: AsyncSession, target: str, rows: Iterable[tuple[Any, ...]]) -> None:
    """COPY is about 20 times faster than INSERT for 100,000 rows. It joins the transaction of the session."""
    connection = await (await session.connection()).get_raw_connection()
    driver: Any = connection.driver_connection
    async with driver.cursor() as cursor, cursor.copy(f"COPY {target} FROM STDIN") as copy:
        for row in rows:
            await copy.write_row(row)


def _version(embedder: Embedder, texts: Sequence[str], meanings: Sequence[str]) -> str:
    """Changes with a text, with the embedding model and with the rules that split a text into words."""
    rules = files("niryat_api.search").joinpath("text.py").read_text(encoding="utf-8")
    return hashlib.sha256("\x00".join([embedder.name, rules, *texts, *meanings]).encode()).hexdigest()


async def sync_index(
    database: Database,
    embedder: Embedder,
    kind: Kind,
    ids: Sequence[str],
    texts: Sequence[str],
    meanings: Sequence[str],
) -> bool:
    """Bring the index of one corpus up to date. Returns False if there was nothing to do."""
    release, version = f"search-{kind}", _version(embedder, texts, meanings)
    async with database.session() as session:
        # Several processes can start at the same time. The first one builds the index, the others wait and skip.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(release))))
        current = await session.get(DataRelease, release)
        if current and current.version == version:
            return False
        log.info("search_index_build", corpus=kind, documents=len(ids), model=embedder.name)
        counts = [Counter(tokenize(document)) for document in texts]
        vectors = await asyncio.to_thread(embedder.documents, meanings)
        for name in TABLES:
            await session.execute(delete(table(name, column("kind"))).where(column("kind") == kind))
        frequency = Counter(word for count in counts for word in count)
        await _copy(
            session,
            "search_documents (kind, id, length, embedding)",
            (
                (kind, id_, sum(count.values()), _literal(vector))
                for id_, count, vector in zip(ids, counts, vectors, strict=True)
            ),
        )
        await _copy(
            session, "search_terms (kind, word, documents)", ((kind, *item) for item in frequency.items())
        )
        await _copy(
            session,
            "search_postings (kind, id, word, count)",
            ((kind, id_, *item) for id_, count in zip(ids, counts, strict=True) for item in count.items()),
        )
        await session.merge(DataRelease(name=release, version=version, rows=len(ids)))
        for name in TABLES:
            await session.execute(text(f"ANALYZE {name}"))
    return True
