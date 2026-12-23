"""Protection against password guessing and runaway cost."""

from __future__ import annotations

import ipaddress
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


#: How many guests behind one address can use up their own limit. An office or a mobile network shares one address.
GUESTS_PER_ADDRESS = 5
_MINUTES_PER_DAY = 24 * 60


def guest_bucket(questions_per_guest: int) -> TokenBucket:
    """For new guests and their questions together, so that nobody gets more questions by starting again as a new guest."""
    amount = GUESTS_PER_ADDRESS * questions_per_guest
    return TokenBucket(per_minute=amount / _MINUTES_PER_DAY, burst=amount)


def public_network(host: str) -> str | None:
    """The part of an address that belongs to one customer. None if the address says nothing about who is asking.

    On a laptop everybody is 127.0.0.1, and behind a proxy that hides the address everybody is the proxy. A limit would
    then stop all of them together. A customer with IPv6 owns at least 2^64 addresses, so there the network counts.
    """
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        address = address.ipv4_mapped or address
    if not address.is_global:
        return None
    return str(address) if address.version == 4 else str(ipaddress.ip_network((address, 64), strict=False))
