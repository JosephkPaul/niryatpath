"""Types and helpers that several test modules share."""

from collections.abc import Awaitable, Callable

import httpx

SignUp = Callable[..., Awaitable[httpx.AsyncClient]]
