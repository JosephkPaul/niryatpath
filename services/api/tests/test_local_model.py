"""A model on this computer takes long to load. Nobody waits for it."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from niryat_api.assistant.planner import RulePlanner
from niryat_api.assistant.writer import TemplateWriter
from niryat_api.llm.local import LocalModel
from niryat_api.llm.provider import OLLAMA_WINDOW
from niryat_api.settings import Settings


class Ollama:
    """Loads a model when it is asked to, and answers what is in memory."""

    def __init__(self, window: int = OLLAMA_WINDOW, status: int = 200) -> None:
        self.window, self.status = window, status
        self.loaded: list[str] = []
        self.may_finish = asyncio.Event()

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/generate":
            await self.may_finish.wait()
            self.loaded.append(json.loads(request.content)["model"])
            return httpx.Response(self.status, json={})
        models = [{"name": name, "context_length": self.window} for name in self.loaded]
        return httpx.Response(self.status, json={"models": models})


def local(ollama: Any, **settings: Any) -> LocalModel:
    chosen = {"llm_provider": "ollama", "llm_model": "gemma4:e4b-it-qat", **settings}
    return LocalModel(Settings(_env_file=None, **chosen), httpx.MockTransport(ollama))  # type: ignore[call-arg]


async def test_the_model_is_ready_after_the_warm_up() -> None:
    ollama = Ollama()
    model = local(ollama)
    assert not await model.is_ready()
    model.warm_up()
    model.warm_up()  # asks only once
    assert not await model.is_ready()
    ollama.may_finish.set()
    for _ in range(100):
        if await model.is_ready():
            break
        await asyncio.sleep(0.01)
    assert ollama.loaded == ["gemma4:e4b-it-qat"]
    await model.close()


async def test_another_window_would_load_the_model_again() -> None:
    ollama = Ollama(window=4096)
    ollama.loaded = ["gemma4:e4b-it-qat"]
    assert not await local(ollama).is_ready()


async def test_a_name_without_a_tag_means_latest() -> None:
    ollama = Ollama()
    ollama.loaded = ["mymodel:latest"]
    assert await local(ollama, llm_model="mymodel").is_ready()


async def test_without_ollama_nothing_breaks() -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nobody is there")

    model = local(down)
    model.warm_up()
    assert not await model.is_ready()
    await model.close()
    assert await local(down, llm_provider="offline").is_ready()


async def test_while_the_model_loads_templates_write(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    assistant, ollama = app.state.assistant, Ollama()
    model = local(ollama)
    monkeypatch.setattr(assistant, "local_model", model)
    planner, writer = await assistant._ready_brains()
    assert isinstance(planner, RulePlanner) and isinstance(writer, TemplateWriter)
    ollama.may_finish.set()
    for _ in range(100):
        if await model.is_ready():
            break
        await asyncio.sleep(0.01)
    assert await assistant._ready_brains() == (assistant.planner, assistant.writer)
    await model.close()
