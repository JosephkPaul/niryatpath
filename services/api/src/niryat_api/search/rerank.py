"""Cross-encoder re-ranking: reads the question and the passage together, which is slower but more exact."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from niryat_api.compute import compute
from niryat_api.settings import Settings


class Reranker(Protocol):
    async def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


#: The model of the same name without "int8", from the same source, but calculated with 8-bit instead of 32-bit numbers.
#: That is a quarter of the size and about twice as fast. The library does not list it, so we add it.
INT8 = "Xenova/ms-marco-MiniLM-L-6-v2-int8"
#: One text at a time. The compressed model fits its 8-bit numbers to a whole batch, so the same note would get another score
#: beside other notes. It is also faster: texts of a batch are filled up to the longest, and the model reads the filling too.
BATCH = 1


class CrossEncoderReranker:
    def __init__(self, model: str, cache_dir: Path) -> None:
        from fastembed.common.model_description import ModelSource
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        if all(known["model"] != INT8 for known in TextCrossEncoder.list_supported_models()):
            source = ModelSource(hf=INT8.removesuffix("-int8"))
            TextCrossEncoder.add_custom_model(INT8, source, "onnx/model_quantized.onnx")
        # One thread for each question: threads that wait for each other burn time that other questions need.
        self._model = TextCrossEncoder(model, cache_dir=str(cache_dir), threads=1)

    def _scores(self, query: str, texts: Sequence[str]) -> list[float]:
        return [float(score) for score in self._model.rerank(query, list(texts), batch_size=BATCH)]

    async def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        return await compute(self._scores, query, texts)


def create_reranker(settings: Settings) -> Reranker | None:
    if not settings.rerank or settings.embedder == "hashing":
        return None
    return CrossEncoderReranker(settings.reranker_model, settings.model_folder)
