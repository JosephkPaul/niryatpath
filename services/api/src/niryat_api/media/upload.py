"""Takes files and recordings from the browser with a hard limit, and keeps them in memory only."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import aclosing
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.formparsers import MultiPartException, MultiPartParser

from niryat_api.errors import TooLarge, Unprocessable

#: For the lines around the file in a form.
_ENVELOPE = 16 * 1024


async def limited(request: Request, limit: int, advice: str) -> AsyncGenerator[bytes]:
    """The body of a request piece by piece. Stops at the limit, whatever length the client announced."""
    announced = request.headers.get("content-length", "")
    if announced.isdigit() and int(announced) > limit:
        raise TooLarge(advice)
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise TooLarge(advice)
        yield chunk


async def body_of(request: Request, limit: int, advice: str) -> bytes:
    async with aclosing(limited(request, limit, advice)) as chunks:
        return b"".join([chunk async for chunk in chunks])


class UploadRoute(APIRoute):
    """Reads the form before FastAPI does.

    FastAPI has no limit for the size of a file and writes files above 1 MB to the disk. We promise the user that a
    document is not stored.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_upload(request: Request) -> Response:
            megabytes = request.app.state.services.settings.max_upload_mb
            limit = megabytes * 1024 * 1024 + _ENVELOPE
            if not request.headers.get("content-type", "").startswith("multipart/form-data"):
                raise Unprocessable("Please send the file in a form with the field 'file'.")
            advice = f"This file is too large. Please choose one with at most {megabytes} MB."
            async with aclosing(limited(request, limit, advice)) as chunks:
                parser = MultiPartParser(request.headers, chunks, max_files=1, max_fields=5)
                parser.spool_max_size = limit + 1  # never reached, so nothing goes to the disk
                try:
                    form = await parser.parse()
                except MultiPartException as error:
                    raise Unprocessable("The upload was not complete. Please try again.") from error
            request._form = form  # where the request keeps a form that was read before
            return await handle(request)

        return handle_upload
