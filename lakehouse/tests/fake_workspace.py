"""A Databricks workspace that only pretends. It answers just enough for ``databricks bundle validate`` and ``plan``.

So the bundle is checked on every pull request without an account, a password or any cost.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

USER = "asha@example.com"
HOME = {"/", "/Workspace", "/Workspace/Users", f"/Workspace/Users/{USER}"}
ANSWERS: dict[str, Any] = {
    "/api/2.0/preview/scim/v2/Me": {"id": "1", "userName": USER, "groups": [{"display": "admins"}]},
    "/api/2.0/permissions/directories/7": {
        "access_control_list": [{"user_name": USER, "all_permissions": [{"permission_level": "CAN_MANAGE"}]}]
    },
    "/api/2.0/sql/warehouses": {"warehouses": [{"id": "abc123", "name": "Serverless Starter Warehouse"}]},
}


class _Handler(BaseHTTPRequestHandler):
    seen: list[str]
    folders: set[str]

    def _find(self) -> Any:
        url, length = urlsplit(self.path), int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        self.seen.append(f"{self.command} {url.path}")
        if url.path == "/api/2.0/workspace/mkdirs":
            self.folders.add(json.loads(body)["path"])
            return {}
        if url.path == "/api/2.0/workspace/get-status":
            path = parse_qs(url.query)["path"][0]
            return (
                {"path": path, "object_type": "DIRECTORY", "object_id": 7} if path in self.folders else None
            )
        return ANSWERS.get(url.path)

    def _answer(self) -> None:
        found = self._find()
        missing = {"error_code": "RESOURCE_DOES_NOT_EXIST", "message": "This workspace only pretends."}
        body = json.dumps(missing if found is None else found).encode()
        self.send_response(404 if found is None else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = _answer

    def log_message(self, *_: object) -> None:
        pass


@contextmanager
def fake_workspace() -> Iterator[tuple[str, list[str]]]:
    """The address, and the list of requests so far."""
    seen: list[str] = []
    handler = type("Handler", (_Handler,), {"seen": seen, "folders": set(HOME)})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen
    finally:
        server.shutdown()
        server.server_close()
