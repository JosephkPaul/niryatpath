"""Many people at once. ``loadtest/users.py`` measures the whole system, these tests keep the reasons for its speed."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from collections.abc import AsyncIterator

import httpx
import pytest
from helpers import SignUp
from niryat_api.compute import compute
from niryat_api.routers import accounts
from niryat_api.services import Services
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool


@pytest.fixture
async def single_connection(services: Services, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """A pool with one connection: a request that keeps it and asks for a second one gets an error after a second."""
    engine = create_async_engine(
        services.settings.sqlalchemy_url,
        poolclass=AsyncAdaptedQueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=1,
    )
    monkeypatch.setattr(services.database, "_sessions", async_sessionmaker(engine, expire_on_commit=False))
    yield
    await engine.dispose()


@pytest.mark.usefixtures("single_connection")
async def test_no_request_waits_for_a_second_connection(sign_up: SignUp) -> None:
    """Otherwise a few of them at the same time take all connections and then wait for each other."""
    browser = await sign_up()
    question = {"question": "How much duty do I save on 50000 euro of cotton t-shirts?"}
    answer = await browser.post("/api/v1/assistant/ask", json=question)
    assert "event: answer" in answer.text
    conversation = (await browser.get("/api/v1/assistant/conversations")).json()[0]["id"]
    decision = await browser.post(
        f"/api/v1/assistant/conversations/{conversation}/decision", json={"approved": True}
    )
    assert decision.status_code == 422  # nothing to approve
    plan = await browser.post("/api/v1/my/plans", json={"product_code": "610910", "destination": "DE"})
    assert plan.status_code == 202


@pytest.mark.usefixtures("single_connection")
async def test_nobody_keeps_a_connection_while_a_password_is_checked(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(*_: object) -> bool:
        time.sleep(1.2)  # longer than the pool waits
        return False

    monkeypatch.setattr(accounts, "verify_password", slow)
    people = [{"email": f"{name}@example.com", "password": "wrong password"} for name in ("asha", "ravi")]
    answers = await asyncio.gather(*(client.post("/api/v1/auth/login", json=person) for person in people))
    assert [answer.status_code for answer in answers] == [401, 401]


async def test_long_calculations_leave_one_core_to_everybody_else() -> None:
    lock, running, most = threading.Lock(), 0, 0

    def work(seconds: float) -> float:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(seconds)
        with lock:
            running -= 1
        return seconds

    cores = os.cpu_count() or 1
    assert await asyncio.gather(*(compute(work, 0.02) for _ in range(3 * cores))) == [0.02] * 3 * cores
    assert most <= max(1, cores - 1)
