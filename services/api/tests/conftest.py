"""Shared fixtures: one application per test process, with a recorded rules engine and no downloads."""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import sys
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from helpers import SignUp
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.main import create_app
from niryat_api.security import CSRF_HEADER
from niryat_api.services import Services
from niryat_api.settings import Settings

RECORDED = Path(__file__).parent / "recorded"
BROWSER = {CSRF_HEADER: "web"}


def _plain(value: Any) -> Any:
    """JSON in a form to compare, where the amounts "5" and "5.0000" are equal."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    try:
        return f"{Decimal(value).normalize():f}"
    except (InvalidOperation, TypeError, ValueError):
        return value


def _key(method: str, path: str, body: Any) -> str:
    return json.dumps([method, path, _plain(body)], sort_keys=True)


@cache
def _recordings() -> dict[str, tuple[int, Any]]:
    found = {}
    for path in sorted(RECORDED.glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        found[_key(case["method"], case["path"], case["body"])] = (case["status"], case["response"])
    for case in json.loads(gzip.decompress((RECORDED / "evaluations.json.gz").read_bytes())):
        found[_key("POST", "/v1/origin/evaluations", case["body"])] = (case["status"], case["response"])
    return found


def recorded_engine(request: httpx.Request) -> httpx.Response:
    """Replays real answers of the Java service. ``test_engine_contract.py`` checks that they are still true."""
    body = json.loads(request.content or b"null")
    if found := _recordings().get(_key(request.method, request.url.path, body)):
        return httpx.Response(found[0], json=found[1])
    if request.url.path.startswith("/actuator"):
        return httpx.Response(200, json={"status": "UP"})
    raise AssertionError(f"No recording for {request.method} {request.url.path} {request.content.decode()}")


@pytest.fixture(scope="session")
def event_loop_policy() -> asyncio.AbstractEventLoopPolicy:
    if sys.platform == "win32" and os.environ.get("NIRYAT_TEST_DATABASE_URL"):
        return asyncio.WindowsSelectorEventLoopPolicy()  # psycopg cannot use the default loop of Windows
    return asyncio.DefaultEventLoopPolicy()


def _new_database() -> str:
    """With NIRYAT_TEST_DATABASE_URL the same tests run on PostgreSQL, each time in a fresh database."""
    server = os.environ.get("NIRYAT_TEST_DATABASE_URL", "")
    if not server:
        return ""
    import psycopg

    name = f"niryat_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{name}"')
    return server.rpartition("/")[0] + f"/{name}"


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    url = _new_database()
    return Settings(
        _env_file=None,
        environment="test",
        state_dir=tmp_path_factory.mktemp("state"),
        shared_dir=tmp_path_factory.mktemp("shared"),  # never the real documents and models of this computer
        embedder="hashing",
        llm_provider="offline",
        database_url=url,
        index_backend="pgvector" if url else "faiss",
        run_worker=False,  # tests run jobs themselves, one at a time
        sign_in_limit_address=100_000,  # all test users share one address
    )


@pytest.fixture(scope="session")
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    started, finished = asyncio.Event(), asyncio.Event()

    async def live() -> None:
        """Opens and closes the app in one task, as a server does. The MCP library insists on that."""
        async with application.router.lifespan_context(application):
            started.set()
            await finished.wait()

    life = asyncio.create_task(live())
    waiting = asyncio.create_task(started.wait())
    await asyncio.wait([life, waiting], return_when=asyncio.FIRST_COMPLETED)
    if life.done():
        waiting.cancel()
        await life  # shows why the app did not start
    services: Services = application.state.services
    await services.engine.close()
    services.engine = RulesEngine(settings, transport=httpx.MockTransport(recorded_engine))
    yield application
    finished.set()
    await life


@pytest.fixture(scope="session")
def services(app: FastAPI) -> Services:
    result: Services = app.state.services
    return result


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """A browser that is not signed in."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=BROWSER) as browser:
        yield browser


@pytest.fixture
async def sign_up(app: FastAPI) -> AsyncIterator[SignUp]:
    """Creates as many signed-in browsers as a test needs."""
    browsers: list[httpx.AsyncClient] = []

    async def create(name: str = "Asha") -> httpx.AsyncClient:
        browser = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=BROWSER, timeout=30
        )
        browsers.append(browser)
        response = await browser.post(
            "/api/v1/auth/register",
            json={
                "email": f"{uuid.uuid4().hex}@example.com",
                "password": "correct horse battery",
                "name": name,
                "business_name": f"{name} Exports",
            },
        )
        assert response.status_code == 201, response.text
        return browser

    yield create
    for browser in browsers:
        await browser.aclose()


@pytest.fixture
async def asha(sign_up: SignUp) -> httpx.AsyncClient:
    return await sign_up("Asha")
