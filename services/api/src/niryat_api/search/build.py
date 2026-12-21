"""Creates the search services for the configured backend."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select

from niryat_api.database.models import CatalogueProduct, KnowledgePassage
from niryat_api.database.session import Database
from niryat_api.search.embedding import Embedder, cached_matrix
from niryat_api.search.knowledge import KnowledgeSearch
from niryat_api.search.lexical import Bm25
from niryat_api.search.products import ProductSearch
from niryat_api.search.rerank import create_reranker
from niryat_api.search.sources import CandidateSource, LocalSource
from niryat_api.search.vectors import ChromaStore, FaissStore, VectorStore
from niryat_api.settings import Settings


def passage_text(passage: KnowledgePassage) -> str:
    return f"{passage.title}. {passage.heading}\n{passage.text}"


def product_meaning(product: CatalogueProduct) -> str:
    """The text to embed: short names only. The long legal wording is left to BM25, which reads it for free."""
    return f"{product.name}. {product.keywords}"[:160].strip()


def _local(
    settings: Settings,
    embedder: Embedder,
    name: str,
    ids: Sequence[str],
    texts: Sequence[str],
    meanings: Sequence[str] | None = None,
) -> LocalSource:
    """``texts`` feed the word index, ``meanings`` (default: the same) feed the vector index."""
    matrix = cached_matrix(embedder, name, meanings or texts, settings.state_dir / "index")
    vectors: VectorStore
    if settings.index_backend == "chroma":
        vectors = ChromaStore(matrix, settings.state_dir / "chroma", name)
    else:
        vectors = FaissStore(matrix)
    return LocalSource(ids, Bm25(texts), vectors, embedder)


async def build_search(
    settings: Settings, database: Database, embedder: Embedder
) -> tuple[ProductSearch, KnowledgeSearch]:
    async with database.session() as session:
        products = list(await session.scalars(select(CatalogueProduct).order_by(CatalogueProduct.hs6)))
        passages = list(await session.scalars(select(KnowledgePassage).order_by(KnowledgePassage.id)))

    product_source: CandidateSource
    passage_source: CandidateSource
    if settings.index_backend == "pgvector":
        from niryat_api.search.postgres import PostgresSource, sync_index

        if settings.migrate_on_start:
            names = [p.hs6 for p in products]
            await sync_index(
                database,
                embedder,
                "products",
                names,
                [p.search_text for p in products],
                [*map(product_meaning, products)],
            )
            notes = [passage_text(p) for p in passages]
            await sync_index(database, embedder, "passages", [p.id for p in passages], notes, notes)
        product_source = PostgresSource(database, embedder, "products")
        passage_source = PostgresSource(database, embedder, "passages")
    else:
        product_source = _local(
            settings,
            embedder,
            "products",
            [p.hs6 for p in products],
            [p.search_text for p in products],
            [product_meaning(p) for p in products],
        )
        if settings.index_backend == "databricks":
            from niryat_api.search.databricks import DatabricksSource

            passage_source = DatabricksSource(settings)
        else:
            passage_source = _local(
                settings, embedder, "passages", [p.id for p in passages], [passage_text(p) for p in passages]
            )
    return (
        ProductSearch(products, product_source),
        KnowledgeSearch({p.id: p for p in passages}, passage_source, create_reranker(settings)),
    )
