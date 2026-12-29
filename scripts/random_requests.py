"""Sends about 2,700 random and broken requests to every address of a running API, with Schemathesis.

    uv run python scripts/random_requests.py http://127.0.0.1:8000

It reads in the API description what an address takes, and tries values that nobody thought of: empty, far too long, negative,
other alphabets. No answer may be a crash (500), and every answer has to look as described. Only for a copy on this computer,
never for the live app: it creates and deletes data.
"""

from __future__ import annotations

import subprocess
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
UV = str(tool) if (tool := ROOT / ".tools/uv/Scripts/uv.exe").exists() else "uv"
#: Leaves these out: a guest that signs out or deletes itself gets no further, and both others need a model for speech.
LEFT_OUT = "^(logout|delete_account|listen|read)_api"


def guest_session(address: str) -> str:
    request = urllib.request.Request(  # noqa: S310 - only addresses of this computer, see main
        f"{address}/api/v1/auth/guest",
        data=b'{"locale": "en"}',
        headers={"content-type": "application/json", "x-niryat-client": "web"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return str(response.headers["set-cookie"]).split(";", 1)[0]


def main() -> int:
    address = sys.argv[1].rstrip("/")
    if urlsplit(address).hostname not in ("127.0.0.1", "localhost"):
        sys.exit("Only for an API on this computer.")
    command = (
        *(UV, "tool", "run", "schemathesis@4.36.5", "run", str(ROOT / "web/openapi.json"), "--url", address),
        *("--header", f"Cookie: {guest_session(address)}", "--header", "x-niryat-client: web"),
        *("--exclude-operation-id-regex", LEFT_OUT),
        *("--checks", "not_a_server_error,response_schema_conformance,content_type_conformance"),
        *("--max-examples", "25", "--workers", "4", "--request-timeout", "20", "--no-color"),
    )
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
