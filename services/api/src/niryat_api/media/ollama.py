"""Shows sounds and pictures to the model in Ollama."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from niryat_api.errors import ServiceUnavailable
from niryat_api.llm.provider import DEFAULT_MODELS, OLLAMA_KEEP_ALIVE, OLLAMA_WINDOW, model_name
from niryat_api.settings import Settings

log = structlog.get_logger()
_SHOW_TIMEOUT_S = 2.0


def sense_model(settings: Settings, chosen: str) -> str:
    """The model for a sense. Without a setting of its own it is the one that writes, which is loaded already."""
    if chosen:
        return chosen
    return model_name(settings) if settings.llm_provider == "ollama" else DEFAULT_MODELS["ollama"]


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    #: False when the model was stopped at its limit, often in the middle of an endless repetition.
    is_complete: bool


class OllamaSense:
    """One model with one ability, "audio" or "vision".

    All calls go through the chat endpoint with the window of the app. The endpoint for transcriptions uses a window of
    its own, so Ollama loads the model again before and after each recording, which takes more than 20 seconds.
    """

    def __init__(
        self, url: str, model: str, ability: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.model = model
        self._url = url
        self._ability = ability
        self._transport = transport
        self._is_able = False

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self._url, timeout=timeout, transport=self._transport)

    async def is_available(self) -> bool:
        """Asks Ollama until the answer is yes once, because somebody may install the model while the app runs."""
        if not self._is_able:
            try:
                async with self._client(_SHOW_TIMEOUT_S) as client:
                    answer = (await client.post("/api/show", json={"model": self.model})).raise_for_status()
                self._is_able = self._ability in answer.json().get("capabilities", [])
            except (httpx.HTTPError, ValueError, AttributeError):
                return False
        return self._is_able

    async def ask(
        self,
        system: str,
        prompt: str,
        media: Sequence[bytes],
        *,
        max_tokens: int,
        timeout_s: float,
        schema: dict[str, Any] | None = None,
    ) -> Reply:
        body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "think": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {"temperature": 0, "num_ctx": OLLAMA_WINDOW, "num_predict": max_tokens},
            "messages": [
                {"role": "system", "content": system},
                # Ollama takes sounds in the same field as pictures and looks at the content.
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(item).decode() for item in media],
                },
            ],
        }
        if schema is not None:
            body["format"] = schema
        try:
            async with self._client(timeout_s) as client:
                answer = (await client.post("/api/chat", json=body)).raise_for_status().json()
            return Reply(str(answer["message"]["content"]).strip(), answer.get("done_reason") != "length")
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            # Only the kind of error: the message could repeat what somebody said or showed.
            log.warning("sense_failed", ability=self._ability, model=self.model, error=type(error).__name__)
            raise ServiceUnavailable(
                "The language model on this computer did not answer. Please try again in a minute, or type your question."
            ) from error
