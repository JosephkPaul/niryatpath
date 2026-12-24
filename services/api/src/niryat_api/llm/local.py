"""Is the language model on this computer ready?

Ollama loads a model from the disk when somebody asks for it, which can take more than a minute. No user should wait for
that. So the app loads the model in the background and writes with templates until it is there.
"""

from __future__ import annotations

import asyncio

import httpx
import structlog

from niryat_api.llm.provider import OLLAMA_KEEP_ALIVE, OLLAMA_WINDOW, model_name
from niryat_api.settings import Settings

log = structlog.get_logger()
_ASK_TIMEOUT_S = 2.0
_LOAD_TIMEOUT_S = 600.0


def _full_name(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


class LocalModel:
    """Other providers keep their models ready, so for them the answer is always yes."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._is_local = settings.llm_provider == "ollama"
        self._names = {_full_name(model_name(settings, "write")), _full_name(model_name(settings, "plan"))}
        self._url = settings.ollama_url
        self._transport = transport
        self._loading: asyncio.Task[None] | None = None

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self._url, timeout=timeout, transport=self._transport)

    async def is_ready(self) -> bool:
        """In memory and with the window that we use. With another window Ollama would load it again."""
        if not self._is_local:
            return True
        try:
            async with self._client(_ASK_TIMEOUT_S) as client:
                loaded = (await client.get("/api/ps")).raise_for_status().json()["models"]
        except (httpx.HTTPError, ValueError, KeyError):
            return False
        ready = {model["name"] for model in loaded if model.get("context_length") == OLLAMA_WINDOW}
        return self._names <= ready

    def warm_up(self) -> None:
        """Loads the model in the background, unless that is already happening."""
        if self._is_local and (self._loading is None or self._loading.done()):
            self._loading = asyncio.create_task(self._load())

    async def _load(self) -> None:
        for name in sorted(self._names):
            body = {"model": name, "keep_alive": OLLAMA_KEEP_ALIVE, "options": {"num_ctx": OLLAMA_WINDOW}}
            try:
                async with self._client(_LOAD_TIMEOUT_S) as client:
                    (await client.post("/api/generate", json=body)).raise_for_status()
            except httpx.HTTPError as error:  # without the model the app still answers
                log.warning(
                    "local_model_not_loaded", model=name, error=f"{type(error).__name__}: {error}"[:200]
                )
            else:
                log.info("local_model_ready", model=name)

    async def close(self) -> None:
        if self._loading is not None and not self._loading.done():
            self._loading.cancel()
            await asyncio.gather(self._loading, return_exceptions=True)
