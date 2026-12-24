"""Hooks for Lambda SnapStart.

Lambda starts the program once, takes a picture of its memory, and later starts every new instance from that picture. What
takes seconds, such as loading the search models, must therefore happen before. What must differ between instances, such as
random numbers and open connections, must happen after.
"""

from __future__ import annotations

import random

from fastapi import APIRouter

from niryat_api.deps import ServicesDep

router = APIRouter(prefix="/snapstart", include_in_schema=False)


@router.post("/before", status_code=204)
async def before(services: ServicesDep) -> None:
    """Load everything that the first question would load, then close all connections."""
    await services.products.search("cotton shirt")
    await services.knowledge.search(["When does the agreement start?"])
    await services.database.close()  # the pool opens new connections by itself


@router.post("/after", status_code=204)
async def after() -> None:
    """Without this, all instances would draw the same "random" waiting times and retry at the same moment."""
    random.seed()
