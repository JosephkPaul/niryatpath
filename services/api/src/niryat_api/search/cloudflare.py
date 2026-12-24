"""Embeddings from Cloudflare Workers AI, for a server that is too small to hold a model in its memory.

https://developers.cloudflare.com/workers-ai/models/
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx
import numpy as np
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_random_exponential

from niryat_api.search.embedding import EmbeddingUnavailable, Matrix
from niryat_api.settings import Settings

#: The model of FastEmbedder, so that the measured quality of the search stays.
DEFAULT_MODEL = "@cf/baai/bge-small-en-v1.5"
#: The model that reads the users' own PDFs (edge/src/models.ts).
FILES_MODEL = "@cf/google/embeddinggemma-2"
_BATCH = 50


class _Busy(Exception):
    """Too many requests at once, or a short problem at Cloudflare."""


class CloudflareEmbedder:
    dimensions = 384

    def __init__(
        self,
        settings: Settings,
        model: str = DEFAULT_MODEL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = model
        #: The models named BGE can sum up a text in two ways. "cls" is the one that they were trained with.
        self._options = {"pooling": "cls"} if "/bge-" in model else {}
        self._http = httpx.Client(
            base_url=settings.cloudflare_ai_url,
            headers={"authorization": f"Bearer {settings.cloudflare_token.get_secret_value()}"},
            timeout=30,
            transport=transport,
        )

    def documents(self, texts: Sequence[str]) -> Matrix:
        parts = [self._embed(texts[start : start + _BATCH]) for start in range(0, len(texts), _BATCH)]
        return np.vstack(parts)

    def query(self, text: str) -> Matrix:
        vector: Matrix = self._embed([text])[0]
        return vector

    def _embed(self, texts: Sequence[str]) -> Matrix:
        try:
            answer = self._ask({self._field: list(texts), **self._options})
        except (_Busy, httpx.HTTPError) as error:
            raise EmbeddingUnavailable(str(error)) from error
        rows = [row["embedding"] if isinstance(row, dict) else row for row in answer["data"]]
        if len(rows) != len(texts):
            raise EmbeddingUnavailable("The model left out a text.")
        matrix = np.asarray(rows, dtype=np.float32)
        length: Matrix = np.linalg.norm(matrix, axis=1, keepdims=True)
        unit: Matrix = matrix / np.maximum(length, 1e-12)
        return unit

    @property
    def _field(self) -> str:
        return "text" if "/bge-" in self.name else "input"

    @retry(
        retry=retry_if_exception_type((_Busy, httpx.TransportError)),
        stop=stop_after_attempt(4),
        wait=wait_random_exponential(multiplier=0.5, max=8),
        reraise=True,
    )
    def _ask(self, body: dict[str, Any]) -> dict[str, Any]:
        response = self._http.post(self.name, json=body)
        # 3036: the free units of the day are used up, so another try would not help.
        if response.status_code in (429, 500, 502, 503, 504) and "3036" not in response.text:
            raise _Busy(f"{self.name}: {response.status_code}")
        if not response.is_success:
            raise EmbeddingUnavailable(f"{self.name}: {response.status_code} {response.text[:200]}")
        answer: dict[str, Any] = response.json()
        # The REST API puts the answer into an envelope, a Worker gets it without one.
        content: dict[str, Any] = answer.get("result", answer)
        return content
