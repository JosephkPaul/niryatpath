import httpx
import numpy as np
import pytest
from niryat_api.search.embedding import HashingEmbedder, cached_matrix
from niryat_api.search.knowledge import articles_in
from niryat_api.search.lexical import Bm25
from niryat_api.search.rerank import create_reranker
from niryat_api.search.sources import LocalSource, fuse
from niryat_api.search.text import tokenize
from niryat_api.search.vectors import ChromaStore, FaissStore
from niryat_api.services import Services
from niryat_api.settings import Settings

DOCUMENTS = [
    "Turmeric powder and whole turmeric",
    "Cotton T-shirts for men",
    "Leather handbags",
    "Cotton yarn, combed",
]


def test_tokenizer_handles_plurals_stop_words_and_hindi() -> None:
    assert tokenize("The duties on shirts and boxes") == ["duty", "shirt", "box"]
    assert "duty" in tokenize("टी-शर्ट पर शुल्क क्या है?")


def test_bm25_prefers_rare_words_and_typing_mistakes_are_repaired() -> None:
    index = Bm25(DOCUMENTS)
    assert index.search("cotton yarn", 2) == [3, 1]
    assert index.vocabulary.repair("Turmric powder") == "turmeric powder"
    assert index.search("rocket", 5) == []


def test_fusion_rewards_agreement_between_both_searches() -> None:
    fused = fuse(["a", "b", "c"], ["c", "d"])
    assert fused[0].id == "c"
    assert fused[0].lexical_rank == 3 and fused[0].dense_rank == 1
    assert {candidate.id for candidate in fused} == {"a", "b", "c", "d"}


@pytest.mark.parametrize("store", ["faiss", "chroma"])
async def test_vector_stores_agree(store: str, tmp_path) -> None:
    embedder = HashingEmbedder()
    matrix = cached_matrix(embedder, "demo", DOCUMENTS, tmp_path)
    vectors = FaissStore(matrix) if store == "faiss" else ChromaStore(matrix, tmp_path / "chroma", "demo")
    source = LocalSource(["t", "s", "h", "y"], Bm25(DOCUMENTS), vectors, embedder)
    assert (await source.candidates("cotton yarn", 3))[0].id == "y"


def test_the_library_learns_about_the_small_model_only_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from fastembed.rerank import cross_encoder

    class NoDownload(cross_encoder.TextCrossEncoder):
        def __init__(self, *_: object, **__: object) -> None: ...

    monkeypatch.setattr(cross_encoder, "TextCrossEncoder", NoDownload)
    settings = Settings(_env_file=None, state_dir=tmp_path)
    assert create_reranker(settings) and create_reranker(settings)
    known = [m for m in NoDownload.list_supported_models() if m["model"] == settings.reranker_model]
    assert [(m["sources"]["hf"], m["model_file"]) for m in known] == [
        ("Xenova/ms-marco-MiniLM-L-6-v2", "onnx/model_quantized.onnx")
    ]


async def test_the_score_of_a_note_does_not_depend_on_its_neighbours(tmp_path, monkeypatch) -> None:
    """The compressed model fits its numbers to the largest one of a batch, and so does this small copy."""
    from fastembed.rerank import cross_encoder

    class Compressed(cross_encoder.TextCrossEncoder):
        def __init__(self, *_: object, **__: object) -> None: ...

        def rerank(self, query, documents, batch_size=64, **_):
            for start in range(0, len(documents), batch_size):
                batch = documents[start : start + batch_size]
                yield from (len(document) / max(map(len, batch)) for document in batch)

    monkeypatch.setattr(cross_encoder, "TextCrossEncoder", Compressed)
    reranker = create_reranker(Settings(_env_file=None, state_dir=tmp_path))
    assert reranker
    alone = await reranker.scores("Which papers?", ["Milk needs a health certificate."])
    beside = await reranker.scores("Which papers?", ["Milk needs a health certificate.", *DOCUMENTS])
    assert beside[0] == alone[0]


def test_embeddings_are_reused_until_a_text_changes(tmp_path) -> None:
    class Counting(HashingEmbedder):
        calls = 0

        def documents(self, texts):
            Counting.calls += 1
            return super().documents(texts)

    embedder = Counting()
    first = cached_matrix(embedder, "demo", DOCUMENTS, tmp_path)
    again = cached_matrix(embedder, "demo", DOCUMENTS, tmp_path)
    assert np.array_equal(first, again) and Counting.calls == 1
    cached_matrix(embedder, "demo", [*DOCUMENTS, "Honey"], tmp_path)
    assert Counting.calls == 2
    assert len(list(tmp_path.glob("demo-*.npy"))) == 1


async def test_notes_about_the_users_product_come_first(services: Services) -> None:
    hits = await services.knowledge.search(
        ["Which origin rule applies to my product?"], code="610910", limit=5
    )
    assert any("textiles" in hit.passage.id for hit in hits)
    assert not any("gems" in hit.passage.id for hit in hits[:3])


async def test_search_is_quick(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/products/search", params={"q": "stainless steel water bottle"})
    assert response.elapsed.total_seconds() < 1


async def test_whoever_names_an_article_gets_the_notes_about_it(services: Services) -> None:
    assert articles_in("see Articles 3.9 and 3.10, or article 7") == {"3.9", "3.10", "7"}
    hits = await services.knowledge.search(["What does Article 3.5 say?"], limit=1)
    assert hits[0].passage.id.startswith("insufficient-operations")
    hits = await services.knowledge.search(["What does Article 3.11 say?"], limit=1)
    assert "Article 3.11" in hits[0].passage.text
