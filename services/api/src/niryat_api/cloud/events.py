"""The second Lambda function: jobs from the queue, and the daily run.

The Lambda Web Adapter turns every event that is not an HTTP request into ``POST /events``. So this is a normal web
application too, and a test needs nothing from AWS.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI

from niryat_api import jobs
from niryat_api.cloud import metrics
from niryat_api.deps import ServicesDep
from niryat_api.errors import Unprocessable, install_error_handlers
from niryat_api.housekeeping import run_daily
from niryat_api.observability import configure_logging
from niryat_api.services import Services
from niryat_api.settings import Settings, get_settings

log = structlog.get_logger()


async def _run(services: Services, record: dict[str, Any]) -> bool:
    """False means: keep the message, try again later."""
    try:
        outcome = await jobs.run_next(services, uuid.UUID(json.loads(record["body"])["job_id"]))
    except (
        Exception
    ):  # for example no database. After a few attempts SQS moves the message to the dead letters.
        log.exception("queue_record_failed", message=record.get("messageId"))
        return False
    if outcome and outcome.status == "queued":
        return await jobs.announce(services.settings, outcome.job_id, outcome.wait_s)
    if outcome and outcome.status == "failed":
        # Its message is done and never becomes a dead letter. So only this number tells the owner.
        metrics.emit("cloud", FailedPlans=1)
    return True


async def from_queue(services: Services, records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    failed = [record["messageId"] for record in records if not await _run(services, record)]
    return {"batchItemFailures": [{"itemIdentifier": id_} for id_ in failed]}


async def daily(services: Services) -> dict[str, Any]:
    await run_daily(services.settings, services.database)
    forgotten = await jobs.overdue(services)
    for job_id in forgotten:
        await jobs.announce(services.settings, job_id)
    return {"announced_again": len(forgotten)}


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()
    configure_logging(as_json=config.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = await Services.start(config)
        yield
        await app.state.services.close()

    app = FastAPI(
        title="NiryatPath tasks", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    install_error_handlers(app)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/events")
    async def events(event: dict[str, Any], services: ServicesDep) -> dict[str, Any]:
        if records := event.get("Records"):
            return await from_queue(services, records)
        if event.get("task") == "daily":
            return await daily(services)
        raise Unprocessable("This function does not know the event.")

    return app
