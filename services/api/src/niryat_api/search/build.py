"""Creates the search services for the configured backend."""

from __future__ import annotations

from collections.abc import Sequence

import structlog
from sqlalchemy import select
from tradecore.library import copy_of, load_document_passages, load_documents

from niryat_api.database.models import CatalogueProduct, KnowledgePassage
from niryat_api.database.session import Database
from niryat_api.search.embedding import Embedder, cached_matrix
from niryat_api.search.knowledge import KnowledgeSearch
from niryat_api.search.lexical import Bm25
from niryat_api.search.library import LibrarySearch, open_index, texts_of, write_index
from niryat_api.search.products import ProductSearch
from niryat_api.search.rerank import Reranker, create_reranker
from niryat_api.search.sources import CandidateSource, LocalSource
from niryat_api.search.vectors import ChromaStore, FaissStore, VectorStore
from niryat_api.settings import Settings

log = structlog.get_logger()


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


def index_library(settings: Settings, embedder: Embedder) -> tuple[int, int]:
    """Make the search index of the official documents. Returns the numbers of all and of new passages."""
    documents = {document.id: document for document in load_documents()}
    passages = load_document_passages(settings.shared)
    if not passages:
        raise FileNotFoundError(
            f"There are no passages in {settings.shared}. Run: tradecore library fetch, then: tradecore library build"
        )
    return len(passages), write_index(settings.shared / "index", embedder, texts_of(documents, passages))


def _open_library(settings: Settings, embedder: Embedder, reranker: Reranker | None) -> LibrarySearch | None:
    """The app also works without the official documents. Then it answers from the notes alone."""
    passages = load_document_passages(settings.shared) if settings.search_library else ()
    if not passages:
        return None
    documents = {document.id: document for document in load_documents()}
    ids, texts = [passage.id for passage in passages], texts_of(documents, passages)
    index = open_index(settings.shared / "index", embedder, ids, texts)
    if index is None:
        log.warning("library_not_indexed", run="python -m niryat_api index-library")
        return None
    copies = {id_ for id_, document in documents.items() if copy_of(document, settings.shared)}
    return LibrarySearch(documents.values(), passages, index, reranker, copies)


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
    reranker = create_reranker(settings)
    library = _open_library(settings, embedder, reranker)
    return (
        ProductSearch(products, product_source),
        KnowledgeSearch({p.id: p for p in passages}, passage_source, reranker, library),
    )
