"""Lets many exporters use a running installation at the same time and measures how long they wait.

    uv run python loadtest/users.py http://127.0.0.1:8000 --users 100 --minutes 3 --report loadtest/reports/mine.md

Everybody signs up, looks for a product, reads its duty and its origin rules, asks the assistant, reads the answer, and
starts again. Between two steps people think for some seconds. Use it only on your own installation. With a model that costs
money, every question costs money, so it is best with ``NIRYAT_LLM_PROVIDER=offline``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import random
import secrets
import ssl
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

PRODUCTS = {
    "cotton shirt": "610910",
    "leather shoes": "640399",
    "frozen shrimp": "030617",
    "basmati rice": "100630",
    "gold jewellery": "711319",
}
#: What an exporter should at most wait for, in seconds: 95 of 100 requests are faster.
TARGETS = {"search": 1.0, "duty": 1.0, "origin": 1.0, "ask": 3.0}


@dataclass
class Record:
    seconds: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    failures: list[str] = field(default_factory=list)


class SignedBody(httpx.Auth):
    """CloudFront wants the hash of the content. The browser does the same (web/src/api/client.ts)."""

    requires_request_body = True

    def auth_flow(self, request: httpx.Request) -> Any:
        request.headers["x-amz-content-sha256"] = hashlib.sha256(request.content).hexdigest()
        yield request


async def step(
    record: Record, browser: httpx.AsyncClient, name: str, method: str, path: str, body: Any = None
) -> None:
    started = time.perf_counter()
    try:
        answer = await browser.request(method, path, json=body)
        # The assistant answers 200 before it starts to work, so an error arrives as an event.
        good = answer.is_success and (name != "ask" or "event: answer" in answer.text)
        if not good:
            record.failures.append(f"{name}: {answer.status_code} {answer.text[:120]}")
    except httpx.HTTPError as error:
        record.failures.append(f"{name}: {type(error).__name__}")
    record.seconds[name].append(time.perf_counter() - started)


async def exporter(
    record: Record, address: str, tls: ssl.SSLContext, end: float, think: float, arrival: float
) -> None:
    await asyncio.sleep(arrival)
    headers = {"x-niryat-client": "loadtest"}
    async with httpx.AsyncClient(
        base_url=address, headers=headers, timeout=60, auth=SignedBody(), verify=tls
    ) as browser:
        person = {
            "email": f"load-{secrets.token_hex(8)}@example.com",
            "password": secrets.token_urlsafe(16),
            "name": "Load",
        }
        await step(record, browser, "sign up", "POST", "/api/v1/auth/register", person)
        if browser.cookies:  # a secure cookie is only sent over https, and a test on a laptop has no https
            browser.headers["cookie"] = "; ".join(f"{c.name}={c.value}" for c in browser.cookies.jar)
        while time.monotonic() < end:
            words, code = random.choice(list(PRODUCTS.items()))
            amount = random.randrange(1_000, 90_000)  # a new amount, so that no answer comes from the cache
            question = {"question": f"How much duty do I save on {amount} euro of {words}?"}
            for name, method, path, body in (
                ("search", "GET", f"/api/v1/products/search?q={words.replace(' ', '+')}", None),
                ("duty", "GET", f"/api/v1/products/{code}", None),
                ("origin", "GET", f"/api/v1/origin/rules/{code}", None),
                ("ask", "POST", "/api/v1/assistant/ask", question),
            ):
                await step(record, browser, name, method, path, body)
                await asyncio.sleep(random.uniform(0.5, 1.5) * think)
        await step(record, browser, "delete", "DELETE", "/api/v1/auth/me", {"password": person["password"]})


def percentile(values: list[float], share: float) -> float:
    return sorted(values)[max(0, math.ceil(len(values) * share) - 1)]


def summary(record: Record, users: int, minutes: float, think: float) -> tuple[str, bool]:
    total = sum(map(len, record.seconds.values()))
    lines = [
        f"{users} users, {minutes:g} minutes, about {think:g} s to think between two steps.",
        f"{total} requests, {len(record.failures)} failed.",
        "",
        "| Step | Requests | Median | 95 % | Slowest | Target for 95 % |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    good = not record.failures
    for name, values in record.seconds.items():
        slow, target = percentile(values, 0.95), TARGETS.get(name)
        good = good and (target is None or slow <= target)
        goal = f"{target:g} s" if target else ""
        lines.append(
            f"| {name} | {len(values)} | {percentile(values, 0.5):.2f} s | {slow:.2f} s | {max(values):.2f} s | {goal} |"
        )
    return "\n".join(lines) + "\n", good


async def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("address")
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--minutes", type=float, default=3)
    parser.add_argument("--think", type=float, default=10, help="average seconds between two steps")
    parser.add_argument("--report", type=Path)
    arguments = parser.parse_args()
    record, end = Record(), time.monotonic() + arguments.minutes * 60
    # People arrive during the first round of four steps. So from then on, somebody is at every step at any moment.
    arrivals = [random.uniform(0, 4 * arguments.think) for _ in range(arguments.users)]
    address = arguments.address.rstrip("/")
    tls = httpx.create_ssl_context()  # one for everybody, because it takes longer to make than a request
    await asyncio.gather(*(exporter(record, address, tls, end, arguments.think, a) for a in arrivals))
    text, good = summary(record, arguments.users, arguments.minutes, arguments.think)
    print(text)
    for failure in sorted(set(record.failures))[:10]:
        print(json.dumps(failure))
    if arguments.report:
        arguments.report.parent.mkdir(parents=True, exist_ok=True)
        arguments.report.write_text(text, encoding="utf-8")
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    asyncio.run(main())
