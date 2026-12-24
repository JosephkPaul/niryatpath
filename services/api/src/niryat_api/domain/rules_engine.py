"""Client for the Java rules engine. It is the only place that decides origin."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import structlog
from pydantic.alias_generators import to_camel, to_snake
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from niryat_api.errors import ServiceUnavailable, Unprocessable
from niryat_api.middleware import EDGE_HEADER
from niryat_api.settings import Settings

log = structlog.get_logger()


class _Busy(Exception):
    """AWS Lambda has no free instance for this call. A moment later it often has one."""


def _rename_keys(value: Any, rename: Callable[[str], str]) -> Any:
    if isinstance(value, dict):
        return {rename(key): _rename_keys(item, rename) for key, item in value.items()}
    if isinstance(value, list):
        return [_rename_keys(item, rename) for item in value]
    return value


class RulesEngine:
    """Java speaks camelCase and Python snake_case. The translation happens here and nowhere else."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        auth: httpx.Auth | None = None
        if settings.rules_engine_aws_region:
            from niryat_api.cloud.sigv4 import SigV4Auth

            auth = SigV4Auth(settings.rules_engine_aws_region, "lambda")
        self._http = httpx.AsyncClient(
            base_url=settings.rules_engine_url,
            timeout=settings.rules_engine_timeout_s,
            transport=transport,
            auth=auth,
            headers={EDGE_HEADER: key} if (key := settings.edge_key.get_secret_value()) else {},
        )

    async def rules(self, code: str) -> dict[str, Any]:
        return await self._call("GET", f"/v1/origin/rules/{code}")

    async def evaluate(self, production: dict[str, Any]) -> dict[str, Any]:
        return await self._translated("/v1/origin/evaluations", production)

    async def landed_cost(self, shipment: dict[str, Any]) -> dict[str, Any]:
        return await self._translated("/v1/landed-costs", shipment)

    async def _translated(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        answer = await self._call("POST", path, _rename_keys(body, to_camel))
        result: dict[str, Any] = _rename_keys(answer, to_snake)
        return result

    async def is_ready(self) -> bool:
        try:
            response = await self._http.get("/actuator/health/readiness", timeout=2)
        except httpx.HTTPError:
            return False
        return response.is_success

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """Every call is a pure calculation, so repeating it after a dropped connection is safe."""
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_random_exponential(multiplier=0.1, max=1),
                retry=retry_if_exception_type((httpx.TransportError, _Busy)),
            ):
                with attempt:
                    response = await self._http.request(method, path, json=body)
                    if response.status_code == 429:
                        raise _Busy("429 Too Many Requests")
        except RetryError as error:
            log.error("rules_engine_unreachable", error=str(error.last_attempt.exception()))
            raise ServiceUnavailable(
                "The origin and cost calculator is not running. Please try again in a minute."
            ) from error
        if response.is_success:
            result: dict[str, Any] = response.json()
            return result
        # Only these two come from the engine and name the wrong field. AWS itself refuses with others, such as 403.
        if response.status_code in (400, 422):
            problem = response.json()
            raise Unprocessable(
                problem.get("detail", "The input was not accepted."), errors=problem.get("errors", [])
            )
        log.error("rules_engine_failed", status=response.status_code)
        raise ServiceUnavailable("The origin and cost calculator had a problem. Please try again.")
