"""The text and the pictures in a PDF file, read by a process that can be stopped."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from typing import Any, Literal

import structlog

from niryat_api.errors import Unprocessable
from niryat_api.media.files import open_picture
from niryat_api.media.layout import Letter, Sheet
from niryat_api.media.pdf_worker import DAMAGED
from niryat_api.media.strips import Picture

log = structlog.get_logger()
#: Five pages take less than two seconds.
MAX_SECONDS = 20.0
#: Fewer letters are the stamp of a scanner app and not the text of the paper.
_FEWEST_LETTERS = 80
#: What a program needs to start. Keys and passwords of the app are not in this list.
_ENVIRONMENT = ("SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME", "LANG", "LD_LIBRARY_PATH")
_WORKER = [sys.executable, "-I", "-X", "utf8", "-m", "niryat_api.media.pdf_worker"]


def _ask_worker(data: bytes, what: Literal["text", "pictures"]) -> list[Any]:
    try:
        done = subprocess.run(  # noqa: S603  (our own module, and the file only goes to its input)
            [*_WORKER, what],
            input=data,
            capture_output=True,
            timeout=MAX_SECONDS,
            env={name: os.environ[name] for name in _ENVIRONMENT if name in os.environ},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        log.warning("pdf_stopped", seconds=MAX_SECONDS)
        raise Unprocessable("This PDF takes too long to open. Please send a photo of the page.") from error
    if done.returncode == 0:
        pages: list[Any] = json.loads(done.stdout)
        return pages
    if done.returncode != DAMAGED:
        log.warning("pdf_crashed", code=done.returncode)
    raise Unprocessable("This PDF is damaged or has a password. Please send a photo of the page.")


def pdf_sheet(data: bytes) -> Sheet | None:
    """The text with its places, or None if the file only holds pictures of pages."""
    pages = _ask_worker(data, "text")
    if sum(map(len, pages)) < _FEWEST_LETTERS:
        return None
    sheet = Sheet()
    for letters in pages:
        sheet.add_page(Letter(*letter) for letter in letters)
    return sheet


def pdf_pictures(data: bytes) -> list[Picture]:
    return [open_picture(base64.b64decode(page)) for page in _ask_worker(data, "pictures")]
