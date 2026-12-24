"""Checks a running installation from the outside, with nothing but the standard library.

python scripts/smoke.py https://d111111abcdef8.cloudfront.net            after a release: only reads
python scripts/smoke.py http://localhost:9080 --with-account             tests only: also signs up, asks and plans
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from typing import Any


class Site:
    def __init__(self, address: str) -> None:
        self._address = address.rstrip("/")
        self._cookie = ""

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, str]:
        content = b"" if body is None else json.dumps(body).encode()
        headers = {"x-niryat-client": "smoke", "content-type": "application/json", "cookie": self._cookie}
        if method != "GET":
            headers["x-amz-content-sha256"] = hashlib.sha256(content).hexdigest()  # CloudFront needs it
        request = urllib.request.Request(  # noqa: S310 - the address comes from the person who runs this
            self._address + path, content if method != "GET" else None, headers, method=method
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
                status, text = response.status, response.read().decode()
                self._cookie = response.headers.get("set-cookie", self._cookie).split(";")[0]
        except urllib.error.HTTPError as error:
            status, text = error.code, error.read().decode(errors="replace")
        print(f"{status} {time.perf_counter() - started:6.2f} s  {method} {path}")
        return status, text


def expect(what: str, is_true: bool, seen: str) -> None:
    if not is_true:
        sys.exit(f"FAILED: {what}\n{seen[:600]}")


def wait_until_ready(site: Site, seconds: int) -> None:
    """The first request after a release can hit a function that is still starting."""
    end = time.monotonic() + seconds
    while True:
        try:
            status, text = site.call("GET", "/api/v1/agreement")
        except OSError as error:
            status, text = 0, str(error)
        if status == 200:
            return
        expect("the API answers", time.monotonic() < end, text)
        time.sleep(3)


def read_only(site: Site) -> None:
    status, text = site.call("GET", "/products/610910")
    expect("a page of the app loads", status == 200 and "<div id=" in text, text)
    status, text = site.call("GET", "/api/v1/products/search?q=cotton+shirt")
    expect("the search finds shirts (database and search models)", status == 200 and '"61' in text, text)
    status, text = site.call("GET", "/api/v1/library")
    expect("the list of documents is there", status == 200 and '"fta-main"' in text, text)
    status, text = site.call("GET", "/api/v1/origin/rules/610910")
    expect("the Java engine answers (signed request)", status == 200 and "610910" in text, text)


def with_account(site: Site) -> None:
    person = {
        "email": f"{secrets.token_hex(8)}@example.com",
        "password": secrets.token_urlsafe(16),
        "name": "Smoke",
    }
    status, text = site.call("POST", "/api/v1/auth/register", person)
    expect("a person can sign up", status == 201, text)
    question = {"question": "How much duty do I save on 50000 euro of cotton t-shirts?"}
    status, text = site.call("POST", "/api/v1/assistant/ask", question)
    expect("the assistant streams a checked answer", "event: answer" in text and "4,800" in text, text)
    status, text = site.call("POST", "/api/v1/my/plans", {"product_code": "610910"})
    expect("a plan can be ordered", status == 202, text)
    plan, end = json.loads(text)["id"], time.monotonic() + 90
    while json.loads(text)["status"] in ("queued", "running"):
        expect("the queue wakes the second function", time.monotonic() < end, text)
        time.sleep(2)
        status, text = site.call("GET", f"/api/v1/my/plans/{plan}")
    expect("the plan is ready", json.loads(text)["status"] == "done", text)
    status, _ = site.call("DELETE", "/api/v1/auth/me", {"password": person["password"]})
    print("the test account is deleted" if status == 204 else f"the test account stays ({status})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("address")
    parser.add_argument("--with-account", action="store_true")
    parser.add_argument("--wait", type=int, default=90, help="seconds until the API must answer")
    arguments = parser.parse_args()
    here = Site(arguments.address)
    wait_until_ready(here, arguments.wait)
    read_only(here)
    if arguments.with_account:
        with_account(here)
    print("Everything works.")
