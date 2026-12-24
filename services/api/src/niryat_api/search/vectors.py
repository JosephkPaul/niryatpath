"""Vector stores for a single process: FAISS (default) and Chroma."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import numpy as np

from niryat_api.search.embedding import Matrix


class VectorStore(Protocol):
    def search(self, vector: Matrix, limit: int) -> list[int]:
        """Row numbers of the closest documents, best first."""


class FaissStore:
    """Exact inner-product search. With a few thousand rows an approximate index would only lose accuracy."""

    def __init__(self, matrix: Matrix) -> None:
        import faiss

        self._index = faiss.IndexFlatIP(matrix.shape[1])
        self._index.add(np.ascontiguousarray(matrix))

    def search(self, vector: Matrix, limit: int) -> list[int]:
        _, ids = self._index.search(vector.reshape(1, -1), limit)
        return [int(i) for i in ids[0] if i >= 0]


class ChromaStore:
    """The same data in ChromaDB, which adds persistence and an HNSW index."""

    def __init__(self, matrix: Matrix, folder: Path, name: str) -> None:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        client = chromadb.PersistentClient(str(folder), settings=ChromaSettings(anonymized_telemetry=False))
        self._collection = client.get_or_create_collection(
            name, metadata={"hnsw:space": "ip"}, embedding_function=None
        )
        if self._collection.count() != len(matrix):
            client.delete_collection(name)
            self._collection = client.create_collection(
                name, metadata={"hnsw:space": "ip"}, embedding_function=None
            )
            for start in range(0, len(matrix), 1000):
                part = matrix[start : start + 1000]
                self._collection.add(ids=[str(start + i) for i in range(len(part))], embeddings=part.tolist())

    def search(self, vector: Matrix, limit: int) -> list[int]:
        found = self._collection.query(query_embeddings=[vector.tolist()], n_results=limit, include=[])
        return [int(i) for i in found["ids"][0]]
