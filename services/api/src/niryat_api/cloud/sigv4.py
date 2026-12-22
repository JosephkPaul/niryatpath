"""Signs requests with the AWS role of this process, so that only our API can call the private rules engine."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import httpx


class SigV4Auth(httpx.Auth):
    """AWS Signature Version 4 for httpx. The credentials come from the usual places and renew themselves."""

    requires_request_body = True

    def __init__(self, region: str, service: str, credentials: Any = None) -> None:
        self._region = region
        self._service = service
        self._credentials = credentials

    def _current(self) -> Any:
        if self._credentials is None:
            from botocore.session import Session

            self._credentials = Session().get_credentials()
        if self._credentials is None:
            raise RuntimeError("There are no AWS credentials to sign the request with.")
        return self._credentials.get_frozen_credentials()

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        from botocore.auth import SigV4Auth as Signer
        from botocore.awsrequest import AWSRequest

        # Only what matters gets signed. A proxy may change headers like "accept-encoding" on the way.
        signed = {name: request.headers[name] for name in ("content-type",) if name in request.headers}
        unsigned = AWSRequest(request.method, str(request.url), headers=signed, data=request.content)
        Signer(self._current(), self._service, self._region).add_auth(unsigned)
        request.headers.update(dict(unsigned.headers.items()))
        yield request
