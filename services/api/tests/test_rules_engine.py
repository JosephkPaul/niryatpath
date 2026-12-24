import httpx
import pytest
from niryat_api.domain import rules_engine
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.errors import ServiceUnavailable, Unprocessable
from niryat_api.settings import Settings


@pytest.fixture
def quick_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rules_engine, "wait_random_exponential", lambda **_: lambda _state: 0)


def engine(handler) -> RulesEngine:
    return RulesEngine(Settings(_env_file=None), transport=httpx.MockTransport(handler))


@pytest.mark.usefixtures("quick_retries")
async def test_a_dropped_connection_is_retried() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) < 3:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"hsCode": "610910"})

    assert (await engine(handler).rules("610910"))["hsCode"] == "610910"
    assert len(calls) == 3


@pytest.mark.usefixtures("quick_retries")
async def test_an_engine_that_stays_down_gives_a_clear_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    down = engine(handler)
    with pytest.raises(ServiceUnavailable, match="not running"):
        await down.rules("610910")
    assert await down.is_ready() is False


@pytest.mark.usefixtures("quick_retries")
async def test_a_busy_engine_is_asked_again() -> None:
    """The address of a Lambda function answers 429 while every instance is busy. The input is fine."""
    busy = httpx.Response(429, json={"Message": "Rate Exceeded."})
    answers = [busy, httpx.Response(200, json={"hsCode": "610910"})]
    assert (await engine(lambda _: answers.pop(0)).rules("610910"))["hsCode"] == "610910"
    with pytest.raises(ServiceUnavailable, match="try again"):
        await engine(lambda _: busy).rules("610910")


async def test_a_refusal_by_the_cloud_is_not_an_input_error() -> None:
    """Without the right to call the function, the answer is 403, and it is not one of our problem documents."""
    with pytest.raises(ServiceUnavailable):
        await engine(lambda _: httpx.Response(403, text="Forbidden")).evaluate({})


async def test_input_errors_and_crashes_are_told_apart() -> None:
    refused = {"detail": "Choose a rule", "errors": [{"field": "ruleId", "message": "unknown"}]}
    with pytest.raises(Unprocessable) as error:
        await engine(lambda _: httpx.Response(422, json=refused)).evaluate({})
    assert error.value.extra["errors"][0]["field"] == "ruleId"
    with pytest.raises(ServiceUnavailable):
        await engine(lambda _: httpx.Response(500, text="boom")).evaluate({})
