"""Plays the parts of AWS that sit between a browser and our functions, so that the cloud version runs on a laptop.

* CloudFront: serves the web app and passes /api on, with the address of the visitor in a header.
* Function URLs: turn a web request into an event, and the answer of the function back into a web response.
* The event source of SQS: hands messages of the queue to the function that runs the tasks.

The emulator of Lambda runs one request at a time, as one instance does. So requests wait in a line here. Real Lambda would
start more instances. Do not use this for anything but tests: it checks no signatures, it only looks whether there is one.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import boto3
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

WEB = Path(os.environ.get("WEB_DIST", "/srv"))
QUEUE = os.environ.get("QUEUE_URL", "")
INVOKE = "/2015-03-31/functions/function/invocations"
HASH = "x-amz-content-sha256"
FUNCTIONS = {name: os.environ.get(f"{name.upper()}_FUNCTION", "") for name in ("api", "engine", "tasks")}
#: Between the start of a streamed answer (status and headers) and its content.
SEPARATOR = b"\0" * 8


class Function:
    def __init__(self, url: str) -> None:
        self._http = httpx.AsyncClient(base_url=url, timeout=600)
        self._free = asyncio.Lock()

    async def invoke(self, event: dict[str, Any]) -> bytes:
        async with self._free:
            return (await self._http.post(INVOKE, json=event)).content


async def as_event(request: Request, path: str, headers: dict[str, str]) -> dict[str, Any]:
    """Payload format 2.0 of function URLs."""
    cookies = [part.strip() for part in headers.pop("cookie", "").split(";") if part.strip()]
    source = request.client.host if request.client else "127.0.0.1"
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": request.url.query,
        "cookies": cookies,
        "headers": headers,
        "queryStringParameters": dict(request.query_params),
        "requestContext": {
            "accountId": "anonymous",
            "apiId": "local",
            "domainName": "local.lambda-url.ap-south-1.on.aws",
            "domainPrefix": "local",
            "http": {
                "method": request.method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": source,
                "userAgent": headers.get("user-agent", ""),
            },
            "requestId": str(uuid.uuid4()),
            "routeKey": "$default",
            "stage": "$default",
            "time": time.strftime("%d/%b/%Y:%H:%M:%S +0000", time.gmtime()),
            "timeEpoch": int(time.time() * 1000),
        },
        "body": base64.b64encode(await request.body()).decode(),
        "isBase64Encoded": True,
    }


def as_response(answer: bytes) -> Response:
    head, separator, content = answer.partition(SEPARATOR)
    start = json.loads(head)
    if "statusCode" not in start:  # the function crashed
        return JSONResponse(start, status_code=502)
    if not separator:
        text = start.get("body") or ""
        content = base64.b64decode(text) if start.get("isBase64Encoded") else text.encode()
    response = Response(content, status_code=start["statusCode"])
    several = {name: ", ".join(values) for name, values in (start.get("multiValueHeaders") or {}).items()}
    for name, value in {**several, **(start.get("headers") or {})}.items():
        if name.lower() not in ("content-length", "transfer-encoding", "connection"):
            response.headers[name] = value
    for cookie in start.get("cookies") or []:
        response.headers.append("set-cookie", cookie)
    return response


async def api(request: Request) -> Response:
    """CloudFront signs the request to the function, and for a request with content it needs the hash of the visitor."""
    if request.method in ("POST", "PUT", "PATCH") and not re.fullmatch(
        "[0-9a-f]{64}", request.headers.get(HASH, "")
    ):
        return JSONResponse({"message": f"The request has no {HASH} header."}, status_code=403)
    headers = {**request.headers, "x-viewer-ip": request.client.host if request.client else ""}
    function: Function = request.app.state.functions["api"]
    return as_response(await function.invoke(await as_event(request, request.url.path, headers)))


async def engine(request: Request) -> Response:
    """The private function URL of the Java engine."""
    if not request.headers.get("authorization", "").startswith("AWS4-HMAC-SHA256 Credential="):
        return JSONResponse({"message": "Forbidden"}, status_code=403)
    function: Function = request.app.state.functions["engine"]
    path = "/" + request.path_params["path"]
    return as_response(await function.invoke(await as_event(request, path, dict(request.headers))))


async def page(request: Request) -> Response:
    """The function at the edge sends every address without a dot to index.html, because the router runs in the browser."""
    path = request.path_params["path"]
    file = WEB / (path if "." in path.rpartition("/")[2] else "index.html")
    return FileResponse(file) if file.is_file() else Response("Not found", status_code=404)


async def deliver(tasks: Function) -> None:
    """What the event source mapping does. A message that failed stays invisible for a while and then comes back."""
    queue = boto3.client("sqs")
    while True:
        found = await asyncio.to_thread(
            queue.receive_message,
            QueueUrl=QUEUE,
            WaitTimeSeconds=5,
            MaxNumberOfMessages=1,
            VisibilityTimeout=20,
        )
        for message in found.get("Messages", []):
            record = {"messageId": message["MessageId"], "body": message["Body"], "eventSource": "aws:sqs"}
            answer = json.loads(await tasks.invoke({"Records": [record]}))
            if answer == {"batchItemFailures": []}:
                queue.delete_message(QueueUrl=QUEUE, ReceiptHandle=message["ReceiptHandle"])
            else:
                print("the function did not finish the message:", answer, flush=True)


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    app.state.functions = {name: Function(url) for name, url in FUNCTIONS.items()}
    worker = asyncio.create_task(deliver(app.state.functions["tasks"])) if QUEUE else None
    yield
    if worker:
        worker.cancel()


METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
app = Starlette(
    lifespan=lifespan,
    routes=[
        Route("/api/{path:path}", api, methods=METHODS),
        Route("/_engine/{path:path}", engine, methods=METHODS),
        Route("/{path:path}", page),
    ],
)
