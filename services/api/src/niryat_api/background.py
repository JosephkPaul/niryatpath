"""What a worker process does all day. The cloud version has no worker: there, events wake a function."""

from __future__ import annotations

import asyncio

from niryat_api.housekeeping import every_day
from niryat_api.jobs import work_forever
from niryat_api.services import Services


async def run_background(services: Services) -> None:
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(work_forever(services))
        tasks.create_task(every_day(services.settings, services.database))
