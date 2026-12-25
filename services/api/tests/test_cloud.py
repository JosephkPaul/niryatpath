"""What only the AWS version uses. Nothing here talks to AWS: the edges are small and get replaced."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import uuid
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from niryat_api import housekeeping, jobs
from niryat_api.assistant import service
from niryat_api.assistant.checkpoints import libpq_address
from niryat_api.assistant.writer import EVERY_LANGUAGE, ModelWriter
from niryat_api.cloud import events, queue, snapstart
from niryat_api.cloud.parameters import FOLDER, ParameterStore
from niryat_api.cloud.sigv4 import SigV4Auth
from niryat_api.database.base import utc_now
from niryat_api.database.models import AnswerCache, DataRelease, Job, RateLimit, UsageEvent
from niryat_api.llm.budget import spent_today
from niryat_api.llm.provider import create_chat_model
from niryat_api.search.databricks import DatabricksSource
from niryat_api.services import Services
from niryat_api.settings import Settings
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from test_assistant import ask

QUEUE = "https://sqs.ap-south-1.amazonaws.com/111122223333/niryat-jobs"


# --- configuration ------------------------------------------------------------------------------------------------------


def test_secrets_come_from_the_parameter_store(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = {
        "jwt_secret": "s" * 40,
        "daily_budget_usd": "2.5",
        "llm_provider": "bedrock",
        "unknown": "ignored",
    }
    asked: list[str] = []

    def read(folder: str) -> dict[str, str]:
        asked.append(folder)
        return stored

    assert ParameterStore(Settings, read)() == {}, "without a folder nobody calls AWS"
    monkeypatch.setenv(FOLDER, "/niryat/prod")
    monkeypatch.setattr("niryat_api.settings.ParameterStore", lambda settings: ParameterStore(settings, read))
    monkeypatch.setenv("NIRYAT_LLM_PROVIDER", "offline")
    settings = Settings(_env_file=None)
    assert asked == ["/niryat/prod"]
    assert settings.signing_key() == "s" * 40
    assert settings.daily_budget_usd == 2.5
    assert settings.llm_provider == "offline", "an environment variable wins"


def test_a_percent_sign_in_the_password_stays_out_of_the_log() -> None:
    """SQLAlchemy takes it as it is. The library of PostgreSQL does not, and repeats the password in its error."""
    library = pytest.importorskip("psycopg.conninfo")
    url = "postgres://niryat:s3cr3t%PASS@db.example.com/app?sslmode=require"
    address = library.conninfo_to_dict(libpq_address(Settings(_env_file=None, database_url=url)))
    assert address.pop("password") == "s3cr3t%PASS"
    assert address == {"user": "niryat", "host": "db.example.com", "dbname": "app", "sslmode": "require"}


def test_the_engine_gets_a_valid_signature() -> None:
    """Checks the signature with the published algorithm, written down a second time."""
    secret, body = "invented", b'{"a":1}'
    keys = SimpleNamespace(access_key="AKIDEXAMPLE", secret_key=secret, token="session")
    auth = SigV4Auth("ap-south-1", "lambda", SimpleNamespace(get_frozen_credentials=lambda: keys))
    request = httpx.Request("POST", "https://abc.lambda-url.ap-south-1.on.aws/v1/landed-costs", content=body)
    request.headers["content-type"] = "application/json"
    signed = next(auth.auth_flow(request))

    found = re.fullmatch(
        r"AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/(\d{8})/ap-south-1/lambda/aws4_request, "
        r"SignedHeaders=([a-z0-9;-]+), Signature=([0-9a-f]{64})",
        signed.headers["authorization"],
    )
    assert found
    day, names, signature = found.groups()
    assert names == "content-type;host;x-amz-date;x-amz-security-token"
    headers = "".join(f"{name}:{signed.headers[name]}\n" for name in names.split(";"))
    canonical = "\n".join(["POST", "/v1/landed-costs", "", headers, names, hashlib.sha256(body).hexdigest()])
    scope = f"{day}/ap-south-1/lambda/aws4_request"
    text = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            signed.headers["x-amz-date"],
            scope,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ]
    )
    key = f"AWS4{secret}".encode()
    for part in (day, "ap-south-1", "lambda", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    assert signature == hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def _namaste(model: str) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": "Namaste"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 3, "output_tokens": 2},
    }


async def test_assistant_and_crew_ask_claude_where_singapore_has_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """AWS has a second address, "bedrock-mantle". Singapore does not offer it, and Mumbai not for this model."""
    pytest.importorskip("langchain_aws")
    import httpx2
    from niryat_api.plans.crew import create_llm

    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=_namaste("claude-haiku-5-5"))

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "invented")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "invented")
    network = httpx2.MockTransport(answer)
    settings = Settings(_env_file=None, llm_provider="bedrock", aws_region="ap-southeast-1")
    assistant: Any = create_chat_model(settings, "plan")
    assistant._async_client._client = httpx2.AsyncClient(transport=network)
    assert (await assistant.ainvoke("Hello")).text == "Namaste"
    crew: Any = create_llm(settings)
    crew._get_sync_client()._client = httpx2.Client(transport=network)
    assert crew.call("Hello") == "Namaste"

    claude = (
        "https://bedrock-runtime.ap-southeast-1.amazonaws.com/model/global.anthropic.claude-haiku-5-5/invoke"
    )
    assert [str(request.url) for request in seen] == [claude, claude]
    assert all("/ap-southeast-1/bedrock/aws4_request" in request.headers["authorization"] for request in seen)
    body = json.loads(seen[0].content)
    assert body["output_config"] == {"effort": "low"}
    assert not {"temperature", "top_p", "top_k", "anthropic_beta", "fallbacks"} & body.keys()


def test_an_older_model_gets_no_option_that_it_does_not_know() -> None:
    pytest.importorskip("langchain_anthropic")
    older = Settings(_env_file=None, llm_provider="anthropic", llm_model="claude-haiku-4-5")
    model: Any = create_chat_model(older)
    assert "output_config" not in model._get_request_payload("Hello"), "Haiku 4.5 has no effort setting"


async def test_every_request_to_databricks_brings_a_fresh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("databricks.sdk")
    import httpx2
    from niryat_api.llm import databricks

    class Workspace:
        host = "https://example.cloud.databricks.com"
        tokens = iter(("first", "second"))

        def authenticate(self) -> dict[str, str]:
            return {"Authorization": f"Bearer {next(self.tokens)}"}

    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=_namaste("databricks-claude-haiku-5-5"))

    network = httpx2.MockTransport(answer)
    monkeypatch.setattr(databricks, "Config", Workspace)
    monkeypatch.setattr(databricks, "DefaultAsyncHttpxClient", partial(httpx2.AsyncClient, transport=network))
    model: Any = create_chat_model(Settings(_env_file=None, llm_provider="databricks"))
    for _ in range(2):
        assert (await model.ainvoke("Hello")).text == "Namaste"
    assert [request.headers["authorization"] for request in seen] == ["Bearer first", "Bearer second"]
    assert seen[0].url == "https://example.cloud.databricks.com/ai-gateway/anthropic/v1/messages"


# --- events -------------------------------------------------------------------------------------------------------------


@pytest.fixture
def announced(services: Services, monkeypatch: pytest.MonkeyPatch) -> list[tuple[uuid.UUID, int]]:
    """A pretend queue."""
    sent: list[tuple[uuid.UUID, int]] = []
    monkeypatch.setattr(services.settings, "job_queue_url", QUEUE)
    monkeypatch.setattr(queue, "send", lambda url, job, delay=0: sent.append((job, delay)))
    return sent


def _records(*jobs_: uuid.UUID | str) -> dict[str, Any]:
    return {
        "Records": [
            {"messageId": f"m{number}", "body": json.dumps({"job_id": str(job)})}
            for number, job in enumerate(jobs_)
        ]
    }


@pytest.fixture
async def tasks(services: Services) -> httpx.AsyncClient:
    app = events.create_app(services.settings)
    app.state.services = services
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://tasks")


async def test_an_ordered_plan_wakes_the_function_and_gets_done(
    asha: httpx.AsyncClient, tasks: httpx.AsyncClient, announced: list[tuple[uuid.UUID, int]]
) -> None:
    ordered = (await asha.post("/api/v1/my/plans", json={"product_code": "420221"})).json()
    assert announced == [(uuid.UUID(ordered["id"]), 0)]
    message = _records(ordered["id"])
    assert (await tasks.post("/events", json=message)).json() == {"batchItemFailures": []}
    assert (await asha.get(f"/api/v1/my/plans/{ordered['id']}")).json()["status"] == "done"
    # SQS may deliver a message twice. The second one finds nothing to do.
    assert (await tasks.post("/events", json=message)).json() == {"batchItemFailures": []}
    assert len(announced) == 1


async def test_a_failed_job_comes_back_later(
    asha: httpx.AsyncClient,
    services: Services,
    tasks: httpx.AsyncClient,
    announced: list[tuple[uuid.UUID, int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(*_: Any) -> dict[str, Any]:
        raise RuntimeError("no luck")

    monkeypatch.setitem(jobs.HANDLERS, "always_fails", fail)
    user = uuid.UUID((await asha.get("/api/v1/auth/me")).json()["id"])
    async with services.database.session() as session:
        job = jobs.enqueue(session, user, "always_fails", {})
    for expected in ([40], [40, 160], [40, 160]):  # the third attempt was the last one
        async with services.database.session() as session:
            await session.execute(update(Job).where(Job.id == job.id).values(run_after=utc_now()))
        assert (await tasks.post("/events", json=_records(job.id))).json() == {"batchItemFailures": []}
        assert [delay for _, delay in announced] == expected


@pytest.mark.parametrize("status", ["queued", "running"])
async def test_a_message_that_comes_too_early_comes_again(
    asha: httpx.AsyncClient,
    services: Services,
    tasks: httpx.AsyncClient,
    announced: list[tuple[uuid.UUID, int]],
    status: str,
) -> None:
    """SQS can deliver a message twice, while the first function is still at work. If that one dies, its job needs a message."""
    ordered = uuid.UUID((await asha.post("/api/v1/my/plans", json={"product_code": "420221"})).json()["id"])
    async with services.database.session() as session:
        later = utc_now() + timedelta(minutes=5)
        await session.execute(update(Job).where(Job.id == ordered).values(status=status, run_after=later))
    announced.clear()
    assert (await tasks.post("/events", json=_records(ordered))).json() == {"batchItemFailures": []}
    [(job, delay)] = announced
    assert job == ordered and 290 < delay <= 300
    async with services.database.session() as session:
        await session.execute(update(Job).where(Job.id == ordered).values(status="done"))
    await tasks.post("/events", json=_records(ordered))
    assert len(announced) == 1, "a finished job needs no message"


async def test_broken_messages_stay_in_the_queue(
    tasks: httpx.AsyncClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer = await tasks.post("/events", json=_records("no-number", uuid.uuid4()))
    assert answer.json() == {"batchItemFailures": [{"itemIdentifier": "m0"}]}
    assert (await tasks.post("/events", json={"task": "dance"})).status_code == 422

    def refuse(*_: Any) -> None:
        raise ConnectionError("the queue is away")

    monkeypatch.setattr(services.settings, "job_queue_url", QUEUE)
    monkeypatch.setattr(queue, "send", refuse)
    assert not await jobs.announce(services.settings, uuid.uuid4())


async def test_the_daily_run_cleans_up_and_finds_forgotten_jobs(
    asha: httpx.AsyncClient,
    services: Services,
    tasks: httpx.AsyncClient,
    announced: list[tuple[uuid.UUID, int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked: list[int] = []

    async def look(_: object) -> int:
        looked.append(1)
        return 0

    monkeypatch.setattr(housekeeping, "check_sources", look)
    monkeypatch.setattr(services.settings, "watch_daily", True)
    user = uuid.UUID((await asha.get("/api/v1/auth/me")).json()["id"])
    old = utc_now() - timedelta(days=3)
    async with services.database.session() as session:
        await session.execute(delete(DataRelease).where(DataRelease.name.in_(["clean_up", "watch"])))
        await session.execute(update(Job).values(status="done"))
        job = jobs.enqueue(session, user, "export_plan", {"product_code": "610910"})
        job.run_after = old
        session.add(RateLimit(key="old", window=1, hits=1, created_at=old))
        session.add(AnswerCache(key="old", answer={}, created_at=old))
    for _ in range(2):  # a second run on the same day does the cleaning only once
        assert (await tasks.post("/events", json={"task": "daily"})).json() == {"announced_again": 1}
    assert looked == [1]
    assert announced == [(job.id, 0)] * 2
    async with services.database.session() as session:
        for table in (RateLimit, AnswerCache):
            rows = select(func.count()).select_from(table).where(table.key == "old")  # type: ignore[attr-defined]
            assert await session.scalar(rows) == 0
        await session.execute(update(Job).values(status="done"))


# --- models that are slow, or stop in the middle ------------------------------------------------------------------------


async def test_a_silent_model_does_not_cost_the_visitor_the_answer(
    asha: httpx.AsyncClient, app: FastAPI, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The library waits for minutes and tries again. Lambda ends the request after two."""

    class Silent:
        def with_structured_output(self, *_: Any, **__: Any) -> Silent:
            return self

        async def ainvoke(self, _: Any) -> Any:
            await asyncio.sleep(3600)

        async def astream(self, _: Any) -> Any:
            await asyncio.sleep(3600)
            yield

    monkeypatch.setattr(service, "PLAN_S", 0.1)
    monkeypatch.setattr(service, "ANSWER_S", 1)
    monkeypatch.setattr(service, "create_chat_model", lambda *_: Silent())
    planner, writer = service.Assistant.brains(services.settings)
    monkeypatch.setattr(app.state.assistant, "planner", planner)
    monkeypatch.setattr(app.state.assistant, "writer", writer)
    async with asyncio.timeout(20):
        answer = await ask(asha, "How much duty on cotton t-shirts, silent test?")
    assert answer["outcome"] == "fallback"
    assert "EUR 960" in answer["text"] and "9.6 %" in json.dumps(answer["results"])


def _spoken(*pieces: str, stop: str | None) -> str:
    """How an answer of Claude travels. Without a reason to stop, the connection broke off."""
    start = {**_namaste("databricks-claude-haiku-5-5"), "content": [], "stop_reason": None}
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": start},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    ]
    for piece in pieces:
        delta = {"type": "text_delta", "text": piece}
        events.append({"type": "content_block_delta", "index": 0, "delta": delta})
    if stop:
        delta = {"stop_reason": stop, "stop_sequence": None}
        events.append({"type": "message_delta", "delta": delta, "usage": {"output_tokens": 2}})
        events.append({"type": "message_stop"})
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)


@pytest.fixture
def speak(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Lets the writer talk to a pretend Databricks, which sends these answers one after the other."""
    pytest.importorskip("databricks.sdk")
    import httpx2
    from niryat_api.llm import databricks

    def use(*answers: str) -> None:
        left = iter(answers)
        sse = {"content-type": "text/event-stream"}
        network = httpx2.MockTransport(lambda _: httpx2.Response(200, headers=sse, text=next(left)))
        monkeypatch.setattr(
            databricks, "DefaultAsyncHttpxClient", lambda auth: httpx2.AsyncClient(transport=network)
        )
        monkeypatch.setattr(databricks, "Config", lambda: SimpleNamespace(host="https://example.com"))
        model = create_chat_model(Settings(_env_file=None, llm_provider="databricks"))
        assert model
        monkeypatch.setattr(app.state.assistant, "writer", ModelWriter(model))

    return use


async def test_an_answer_without_its_end_is_written_again(
    asha: httpx.AsyncClient, speak: Callable[..., None]
) -> None:
    """All numbers in the first half are right. So the check of the text alone would show it, and share it for a day."""
    half, rest = "Today your buyer pays 9.6 % for cotton t-shirts, and", " under the agreement nothing."
    speak(_spoken(half, stop="max_tokens"), _spoken(half, rest, stop="end_turn"))
    answer = await ask(asha, "How much duty on cotton t-shirts, long test?")
    assert answer["outcome"] == "answered"
    # The program adds what it assumed, because nobody should rely on a model for that.
    assert answer["text"].startswith(f"{half}{rest}\n\nI assumed")
    assert "its end is missing" in answer["checks"][0]


async def test_an_answer_that_breaks_off_is_replaced(
    asha: httpx.AsyncClient, speak: Callable[..., None]
) -> None:
    speak(_spoken("Today your buyer pays 9.6 % for cotton t-shirts, and", stop=None))
    answer = await ask(asha, "How much duty on cotton t-shirts, broken test?")
    assert answer["outcome"] == "fallback"
    assert "EUR 960" in answer["text"] and "Today your buyer pays" not in answer["text"]


# --- cost ---------------------------------------------------------------------------------------------------------------


async def test_a_spent_budget_switches_the_models_off(
    asha: httpx.AsyncClient, app: FastAPI, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Paid:
        """A planner and writer that nobody may use today."""

        async def plan(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("this costs money")

        write = plan

    monkeypatch.setattr(app.state.assistant, "planner", Paid())
    monkeypatch.setattr(app.state.assistant, "writer", Paid())
    monkeypatch.setattr(services.settings, "daily_budget_usd", 1.0)
    user = uuid.UUID((await asha.get("/api/v1/auth/me")).json()["id"])
    async with services.database.session() as session:
        spent = UsageEvent(user_id=user, day=utc_now().date(), kind="model_call", model="m", cost_usd=1.01)
        session.add(spent)
        await session.flush()
        assert await spent_today(session) >= 1.01
    # A new question every time, so that no saved answer helps. In letters, because six digits would be a product code.
    letters = "".join(chr(ord("a") + int(digit, 16)) for digit in uuid.uuid4().hex[:8])
    question = f"How much duty on cotton t-shirts, budget test {letters}?"
    answer = await ask(asha, question)
    assert (answer["outcome"], "EUR 960" in answer["text"]) == ("answered", True)
    async with services.database.session() as session:
        await session.delete(await session.get_one(UsageEvent, spent.id))


@pytest.fixture
def last_report(
    asha: httpx.AsyncClient,  # signs in first, because a cookie of the cloud needs https
    services: Services,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Callable[[], dict[str, float]]:
    """Pretends to be in the cloud, and reads the last numbers that CloudWatch would get."""
    monkeypatch.setattr(services.settings, "jwt_secret", SecretStr(services.settings.signing_key()))
    monkeypatch.setattr(services.settings, "environment", "cloud")

    def read() -> dict[str, float]:
        line = [line for line in capsys.readouterr().out.splitlines() if '"_aws"' in line][-1]
        return {name: value for name, value in json.loads(line).items() if isinstance(value, int | float)}

    return read


async def test_the_owner_hears_that_the_model_is_out_of_reach(
    asha: httpx.AsyncClient,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    last_report: Callable[[], dict[str, float]],
) -> None:
    """Users still get a correct answer from a template. So without an alarm nobody would ever notice."""

    class OutOfReach:
        languages = EVERY_LANGUAGE

        async def write(self, _: Any) -> Any:
            raise ConnectionError("no such address")
            yield

    question = "How much duty on cotton t-shirts, alarm test {}?"
    assert (await ask(asha, question.format(1)))["outcome"] == "answered"
    assert last_report()["FailedAnswers"] == 0
    monkeypatch.setattr(app.state.assistant, "writer", OutOfReach())
    assert (await ask(asha, question.format(2)))["outcome"] == "fallback"
    assert last_report()["FailedAnswers"] == 1


async def test_the_owner_hears_that_a_plan_failed(
    asha: httpx.AsyncClient,
    services: Services,
    tasks: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    last_report: Callable[[], dict[str, float]],
) -> None:
    """The message of a plan that failed is done, so it does not become a dead letter, and that alarm stays silent."""

    async def fail(*_: Any) -> dict[str, Any]:
        raise RuntimeError("no luck")

    monkeypatch.setitem(jobs.HANDLERS, "export_plan", fail)
    ordered = (await asha.post("/api/v1/my/plans", json={"product_code": "420221"})).json()
    async with services.database.session() as session:
        last_attempt = update(Job).where(Job.id == uuid.UUID(ordered["id"])).values(attempts=2)
        await session.execute(last_attempt)
    message = _records(ordered["id"])
    assert (await tasks.post("/events", json=message)).json() == {"batchItemFailures": []}
    assert (await asha.get(f"/api/v1/my/plans/{ordered['id']}")).json()["status"] == "failed"
    assert last_report() == {"FailedPlans": 1}


async def test_a_crew_is_paid_even_when_it_fails(
    asha: httpx.AsyncClient,
    services: Services,
    monkeypatch: pytest.MonkeyPatch,
    last_report: Callable[[], dict[str, float]],
) -> None:
    from niryat_api.plans import crew

    tokens = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0)

    async def fail(*_: Any, **__: Any) -> Any:
        raise RuntimeError("the model talked nonsense")

    monkeypatch.setattr(services.settings, "llm_provider", "bedrock")
    monkeypatch.setattr(crew, "create_llm", lambda _: SimpleNamespace(get_token_usage_summary=lambda: tokens))
    monkeypatch.setattr(crew, "run_crew", fail)
    ordered = (await asha.post("/api/v1/my/plans", json={"product_code": "420221"})).json()
    assert await jobs.run_next(services, uuid.UUID(ordered["id"]))
    document = (await asha.get(f"/api/v1/my/plans/{ordered['id']}")).json()["document"]
    assert (document["written_by"], len(document["checks"])) == ("rules", 1)
    user = uuid.UUID((await asha.get("/api/v1/auth/me")).json()["id"])
    async with services.database.session() as session:
        cost = await session.scalar(select(UsageEvent.cost_usd).where(UsageEvent.user_id == user))
    assert float(cost or 0) == pytest.approx(0.10)
    assert last_report() == {"ModelCostUsd": pytest.approx(0.10)}, "the alarm for costs counts plans too"


# --- SnapStart, metrics and AI Search -----------------------------------------------------------------------------------


async def test_the_hooks_answer_an_empty_request(services: Services) -> None:
    app = FastAPI()
    app.state.services = services
    app.include_router(snapstart.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hooks") as hooks:
        assert (await hooks.post("/snapstart/before")).status_code == 204
        assert (await hooks.post("/snapstart/after")).status_code == 204
    await services.database.ping()  # the database still works after its connections were closed


def test_the_hooks_exist_only_in_the_cloud(app: FastAPI) -> None:
    assert not [route for route in app.routes if "snapstart" in str(getattr(route, "path", ""))]


def test_a_metric_is_one_line_that_cloudwatch_understands(capsys: pytest.CaptureFixture[str]) -> None:
    from niryat_api.cloud.metrics import emit

    emit("prod", ModelCostUsd=0.002, Answers=1)
    [line] = capsys.readouterr().out.splitlines()
    record = json.loads(line)
    [definition] = record["_aws"]["CloudWatchMetrics"]
    assert {metric["Name"] for metric in definition["Metrics"]} <= record.keys()
    assert record["Environment"] == "prod"


async def test_ai_search_returns_candidates() -> None:
    asked: list[dict[str, Any]] = []

    def query_index(**question: Any) -> Any:
        asked.append(question)
        return SimpleNamespace(result=SimpleNamespace(data_array=[["start#1", 0.9], ["origin#2", 0.4]]))

    client: Any = SimpleNamespace(vector_search_indexes=SimpleNamespace(query_index=query_index))
    settings = Settings(_env_file=None, databricks_search_index="niryat.ops.notes_index")
    found = await DatabricksSource(settings, client).candidates("When does it start?", 5)
    assert [(hit.id, hit.score) for hit in found] == [("start#1", 0.9), ("origin#2", 0.4)]
    assert asked[0]["query_type"] == "HYBRID"
    with pytest.raises(RuntimeError, match="NIRYAT_DATABRICKS_SEARCH_INDEX"):
        DatabricksSource(Settings(_env_file=None))
