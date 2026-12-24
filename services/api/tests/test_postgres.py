"""PostgreSQL and the local index must find the same things. Runs only with NIRYAT_TEST_DATABASE_URL."""

from __future__ import annotations

from typing import Any

import pytest
from niryat_api.database.models import CatalogueProduct
from niryat_api.search.build import _local, product_meaning
from niryat_api.search.embedding import HashingEmbedder
from niryat_api.search.postgres import PostgresSource, _literal, sync_index
from niryat_api.services import Services
from niryat_api.settings import Settings
from sqlalchemy import select, text

QUERIES = [
    "cotton t-shirt for men",
    "frozen shrimp",
    "turmric powder",  # a typing mistake
    "leather shoes with rubber soles",
    "झींगा",
    "machine parts of iron or steel",
    "cotton cotton cotton shirt",  # a repeated word counts every time
    "xyzzy",  # unknown everywhere
]


@pytest.fixture
def postgres(settings: Settings) -> Settings:
    if not settings.is_postgres:
        pytest.skip("needs NIRYAT_TEST_DATABASE_URL")
    return settings


@pytest.mark.parametrize("query", QUERIES)
async def test_sql_ranks_like_python(postgres: Settings, services: Services, query: str) -> None:
    async with services.database.session() as session:
        products = list(await session.scalars(select(CatalogueProduct).order_by(CatalogueProduct.hs6)))
    embedder = HashingEmbedder()
    local = _local(
        postgres,
        embedder,
        "products",
        [p.hs6 for p in products],
        [p.search_text for p in products],
        [*map(product_meaning, products)],
    )
    expected = await local.candidates(query, 40)
    found = await PostgresSource(services.database, embedder, "products").candidates(query, 40)
    source = PostgresSource(services.database, embedder, "products")
    assert await source.corrected(query) == await local.corrected(query)
    by_words = {c.id: c.lexical_rank for c in expected if c.lexical_rank}
    assert {
        c.id: c.lexical_rank for c in found if c.lexical_rank and c.id in by_words
    }.items() <= by_words.items()
    # HNSW is approximate and the test vectors have many equal distances, so neighbours at the edge may differ.
    nearest = {c.id for c in expected if c.dense_rank}
    assert len(nearest & {c.id for c in found if c.dense_rank}) >= 0.8 * len(nearest)
    assert {c.id for c in expected[:2]} <= {c.id for c in found[:5]}


@pytest.mark.parametrize(
    ("typed", "meant"),
    [
        ("turmric powder", "turmeric powder"),
        ("Frozen shirmp from Kochi", "Frozen shrimp from Kochi"),
        ("leather shose", "leather shoe"),
        ("cotton t-shirt", "cotton t-shirt"),
        ("610910", "610910"),
    ],
)
async def test_sql_repairs_typing_mistakes(
    postgres: Settings, services: Services, typed: str, meant: str
) -> None:
    source = PostgresSource(services.database, HashingEmbedder(), "products")
    assert await source.corrected(typed) == meant


async def test_an_unchanged_index_is_not_built_again(postgres: Settings, services: Services) -> None:
    documents = (["a", "b"], ["red shirt", "blue shoe"], ["red shirt", "blue shoe"])
    embedder = HashingEmbedder()
    async with services.database.session() as session:
        before = await session.scalar(text("SELECT count(*) FROM search_postings"))
    assert await sync_index(services.database, embedder, "test", *documents)  # type: ignore[arg-type]
    assert not await sync_index(services.database, embedder, "test", *documents)  # type: ignore[arg-type]
    async with services.database.session() as session:
        assert await session.scalar(text("SELECT count(*) FROM search_postings")) == before + 4
        await session.execute(text("DELETE FROM search_postings WHERE kind = 'test'"))


async def test_search_uses_the_indexes(postgres: Settings, services: Services) -> None:
    """A change of the SQL must not turn index searches into scans of the whole table."""
    plan = """EXPLAIN SELECT id FROM search_documents WHERE kind = 'products'
              ORDER BY embedding <=> (SELECT embedding FROM search_documents WHERE id = '610910' LIMIT 1) LIMIT 5"""
    async with services.database.session() as session:
        await session.execute(text("SET LOCAL enable_seqscan = off"))
        lines = "\n".join(await session.scalars(text(plan)))
    assert "ix_search_products_vector" in lines


def _rows_read(node: dict[str, Any], table: str) -> float:
    """How many rows of one table a plan really read."""
    here = node["Actual Rows"] * node["Actual Loops"] if node.get("Relation Name") == table else 0
    return here + sum(_rows_read(child, table) for child in node.get("Plans", []))


async def test_a_repeated_word_does_not_read_more(postgres: Settings, services: Services) -> None:
    """The search is public, and 200 letters have room for 33 times the most common word."""
    source, embedder = PostgresSource(services.database, HashingEmbedder(), "products"), HashingEmbedder()
    read = []
    for query in ("other", "other " * 33):
        values = {"words": query.split(), "embedding": _literal(embedder.query(query)), "limit": 40}
        async with services.database.session() as session:
            plan = await session.scalar(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {source._hybrid.text}"), values)
        read.append(_rows_read(plan[0]["Plan"], "search_postings"))
    assert read[0] == read[1] > 1000
