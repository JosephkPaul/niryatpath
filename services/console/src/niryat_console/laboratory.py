"""Runs one question through each step of the search and keeps what every step thought."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

import streamlit as st
from niryat_api.search.knowledge import KnowledgeSearch
from niryat_api.services import Services
from niryat_api.settings import get_settings


@dataclass
class Row:
    note: str
    heading: str
    by_words: int | None
    by_meaning: int | None
    together: int
    relevance: float | None = None
    final: int | None = None


@dataclass
class Experiment:
    corrected: str
    rows: list[Row]
    seconds: dict[str, float] = field(default_factory=dict)


async def explain(knowledge: KnowledgeSearch, question: str, limit: int = 16) -> Experiment:
    started = time.perf_counter()
    corrected = await knowledge.source.corrected(question)
    found = await knowledge.source.candidates(corrected, limit)
    seconds = {"both searches": time.perf_counter() - started}
    rows = []
    for position, candidate in enumerate(found, start=1):
        if passage := knowledge.get(candidate.id):
            rows.append(
                Row(passage.title, passage.heading, candidate.lexical_rank, candidate.dense_rank, position)
            )
    started = time.perf_counter()
    hits = await knowledge.search([question], limit=limit)
    seconds["with re-ranking"] = time.perf_counter() - started
    order = {
        (hit.passage.title, hit.passage.heading): (n, hit.relevance) for n, hit in enumerate(hits, start=1)
    }
    for row in rows:
        row.final, row.relevance = order.get((row.note, row.heading), (None, None))
    return Experiment(corrected, sorted(rows, key=lambda row: row.final or 99), seconds)


class Laboratory:
    """The services of the API in one background thread, because Streamlit itself is not asynchronous."""

    def __init__(self) -> None:
        windows_postgres = sys.platform == "win32" and get_settings().is_postgres
        self._loop = asyncio.SelectorEventLoop() if windows_postgres else asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()
        self._services = self._run(Services.start(get_settings()))

    def _run(self, work: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(work, self._loop).result(timeout=300)

    def explain(self, question: str) -> Experiment:
        result: Experiment = self._run(explain(self._services.knowledge, question))
        return result


@st.cache_resource(show_spinner="Loading the search models")
def laboratory() -> Laboratory:
    return Laboratory()
