"""Cross-encoder re-ranking: reads the question and the passage together, which is slower but more exact."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from niryat_api.settings import Settings


class Reranker(Protocol):
    async def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model: str, cache_dir: Path) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model, cache_dir=str(cache_dir))

    async def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        return await asyncio.to_thread(lambda: [float(s) for s in self._model.rerank(query, list(texts))])


def create_reranker(settings: Settings) -> Reranker | None:
    if not settings.rerank or settings.embedder == "hashing":
        return None
    return CrossEncoderReranker(settings.reranker_model, settings.state_dir / "models")
