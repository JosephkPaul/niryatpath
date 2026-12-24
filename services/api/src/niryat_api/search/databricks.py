"""Hybrid search in Databricks AI Search, for installations where the notes live in Unity Catalog.

``lakehouse/jobs/sync_search_index.py`` creates the index. It follows the table of the notes by itself, so the app never
has to compute the embedding of a note.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from niryat_api.search.sources import Candidate
from niryat_api.settings import Settings

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient


class DatabricksSource:
    def __init__(self, settings: Settings, client: WorkspaceClient | None = None) -> None:
        if not settings.databricks_search_index:
            raise RuntimeError("Set NIRYAT_DATABRICKS_SEARCH_INDEX to catalog.schema.index.")
        if client is None:
            from databricks.sdk import WorkspaceClient

            client = WorkspaceClient()
        self._client = client
        self._index = settings.databricks_search_index

    async def corrected(self, query: str) -> str:
        """The index has no list of words to compare with, and the embedding model copes with most mistakes."""
        return query

    def _ask(self, query: str, limit: int) -> list[Candidate]:
        found = self._client.vector_search_indexes.query_index(
            index_name=self._index, columns=["id"], query_text=query, query_type="HYBRID", num_results=limit
        )
        rows = (found.result.data_array if found.result else None) or []
        # The service has merged the word search and the vector search already. Its score is always the last column.
        return [Candidate(str(row[0]), float(row[-1])) for row in rows]

    async def candidates(self, query: str, limit: int) -> list[Candidate]:
        return await asyncio.to_thread(self._ask, query, limit)
