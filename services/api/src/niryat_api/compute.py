"""Long calculations: sorting notes with a model, and hashing passwords.

They run in threads, so the server goes on with everything else. In a rush they wait in line: one core always stays free,
and each of them is ready sooner than if all shared the processor.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

_line = ThreadPoolExecutor(max(1, (os.cpu_count() or 1) - 1), thread_name_prefix="compute")


async def compute[*Values, Result](work: Callable[[*Values], Result], *values: *Values) -> Result:
    return await asyncio.get_running_loop().run_in_executor(_line, work, *values)
