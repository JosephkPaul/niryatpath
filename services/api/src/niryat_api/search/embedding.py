"""Embedding models behind one small interface."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
import structlog
from numpy.typing import NDArray

from niryat_api.search.text import tokenize
from niryat_api.settings import Settings

Matrix = NDArray[np.float32]
log = structlog.get_logger()
#: A small English model, used unless the settings name another one.
FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"


class EmbeddingUnavailable(Exception):
    """The model does not answer. A search by words alone still works."""


class Embedder(Protocol):
    name: str
    dimensions: int

    def documents(self, texts: Sequence[str]) -> Matrix: ...

    def query(self, text: str) -> Matrix: ...


class FastEmbedder:
    """A small open model that runs on the CPU through ONNX. No key, no network after the first download."""

    def __init__(self, model: str, cache_dir: Path) -> None:
        from fastembed import TextEmbedding

        self._folder = str(cache_dir)
        # One thread for each question, as in rerank.py.
        self._model = TextEmbedding(model, cache_dir=self._folder, threads=1)
        self.name = model
        self.dimensions = int(self.query("size").shape[0])

    def documents(self, texts: Sequence[str]) -> Matrix:
        """For thousands of texts and a single caller, so this time with all cores."""
        from fastembed import TextEmbedding

        model = TextEmbedding(self.name, cache_dir=self._folder)
        return np.vstack(list(model.embed(list(texts), batch_size=64))).astype(np.float32)

    def query(self, text: str) -> Matrix:
        return next(iter(self._model.query_embed(text))).astype(np.float32)


class HashingEmbedder:
    """Deterministic vectors from hashed words. For tests: no download, no semantics, same shape."""

    name = "hashing-384"
    dimensions = 384  # the same as the default model, so that both fit into one table

    def _vector(self, text: str) -> Matrix:
        vector = np.zeros(self.dimensions, dtype=np.float32)
        for token in tokenize(text):
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            vector[int.from_bytes(digest[:4], "big") % self.dimensions] += 1 if digest[4] % 2 else -1
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm else vector

    def documents(self, texts: Sequence[str]) -> Matrix:
        return np.vstack([self._vector(text) for text in texts])

    def query(self, text: str) -> Matrix:
        return self._vector(text)


def create_embedder(settings: Settings) -> Embedder:
    if settings.embedder == "hashing":
        return HashingEmbedder()
    if settings.embedder == "cloudflare":
        from niryat_api.search.cloudflare import DEFAULT_MODEL, CloudflareEmbedder

        return CloudflareEmbedder(settings, settings.embedding_model or DEFAULT_MODEL)
    return FastEmbedder(settings.embedding_model or FASTEMBED_MODEL, settings.model_folder)


def cached_matrix(embedder: Embedder, name: str, texts: Sequence[str], folder: Path) -> Matrix:
    """Embed a corpus once and keep the result until a text or the model changes."""
    digest = hashlib.sha256("\x00".join([embedder.name, *texts]).encode()).hexdigest()[:16]
    path = folder / f"{name}-{digest}.npy"
    if path.exists():
        cached: Matrix = np.load(path)
        return cached
    log.info("embedding_corpus", corpus=name, documents=len(texts), model=embedder.name)
    matrix = embedder.documents(texts)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{name}-*.npy"):
        old.unlink()
    np.save(path, matrix)
    return matrix
