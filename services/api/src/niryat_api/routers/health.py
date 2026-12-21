"""Endpoints for load balancers and monitoring."""

from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from niryat_api.deps import ServicesDep

router = APIRouter(tags=["health"])


class Readiness(BaseModel):
    ready: bool
    database: bool
    rules_engine: bool
    version: str


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """The process is alive."""
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(services: ServicesDep, response: Response) -> Readiness:
    """The process can serve requests. Without the rules engine we still serve everything except origin checks."""
    try:
        await services.database.ping()
        database = True
    except (SQLAlchemyError, OSError):
        database = False
    response.status_code = 200 if database else 503
    return Readiness(
        ready=database,
        database=database,
        rules_engine=await services.engine.is_ready(),
        version=services.settings.version,
    )


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
