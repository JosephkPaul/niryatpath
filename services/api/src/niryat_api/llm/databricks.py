"""Claude in a Databricks workspace.

The workspace speaks the language of the Claude API under ``/ai-gateway/anthropic``, so the normal clients work. But its
tokens expire after an hour. The Databricks SDK renews them, for a person as well as for a service principal or inside a
Databricks App. So every request asks the SDK for a valid one.

https://docs.databricks.com/aws/en/machine-learning/model-serving/query-anthropic-messages
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import httpx2
from anthropic import Anthropic, AsyncAnthropic, DefaultAsyncHttpxClient, DefaultHttpxClient
from databricks.sdk.core import Config


class WorkspaceSignIn(httpx2.Auth):
    def __init__(self, workspace: Config) -> None:
        self._workspace = workspace

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response, None]:
        request.headers.update(self._workspace.authenticate())
        yield request


def _address(workspace: Config) -> dict[str, Any]:
    return {"api_key": "unused", "base_url": f"{workspace.host}/ai-gateway/anthropic"}


def claude(timeout_s: float) -> Anthropic:
    workspace = Config()
    http = DefaultHttpxClient(auth=WorkspaceSignIn(workspace))
    return Anthropic(**_address(workspace), http_client=http, timeout=timeout_s)


def async_claude(timeout_s: float) -> AsyncAnthropic:
    workspace = Config()
    http = DefaultAsyncHttpxClient(auth=WorkspaceSignIn(workspace))
    return AsyncAnthropic(**_address(workspace), http_client=http, timeout=timeout_s)
