"""Protection against password guessing and runaway cost."""

from __future__ import annotations

import time
from collections import OrderedDict


class TokenBucket:
    """Allows ``burst`` calls at once and ``per_minute`` calls on average, for each key.

    The buckets live in this process. Behind several instances the real limit is a little higher, which is
    acceptable for a brake on password guessing. Money limits (questions per day) are counted in the database.
    """

    def __init__(self, *, per_minute: float, burst: int, max_keys: int = 10_000) -> None:
        self._rate = per_minute / 60
        self._burst = burst
        self._max_keys = max_keys
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def allow(self, key: str, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        tokens, updated = self._buckets.pop(key, (float(self._burst), moment))
        tokens = min(self._burst, tokens + (moment - updated) * self._rate)
        allowed = tokens >= 1
        self._buckets[key] = (tokens - 1 if allowed else tokens, moment)
        if len(self._buckets) > self._max_keys:
            self._buckets.popitem(last=False)
        return allowed
