"""Opens one PDF in a process of its own. ``pdf.py`` starts it and stops it.

A PDF is a small program, and PDFium is a large library written in C++. A file of a stranger can make it hang, crash or
fill the memory. A thread cannot be stopped and takes the whole app with it, a process can. It gets no secrets and gives
back nothing but text and pictures.
"""

from __future__ import annotations

import base64
import io
import json
import sys
from collections.abc import Iterator
from typing import Any

import pypdfium2 as pdfium

#: Exit code for a file that cannot be opened: damaged, or with a password.
DAMAGED = 3
MAX_PAGES = 5
_MAX_LETTERS = 20_000
_LONGEST_SIDE = 2600
_MAX_MEMORY = 1_500_000_000


def _limit_memory() -> None:
    """Linux only. On Windows the limit of time has to do."""
    try:
        import resource
    except ImportError:
        return
    resource.setrlimit(resource.RLIMIT_AS, (_MAX_MEMORY, _MAX_MEMORY))  # type: ignore[attr-defined,unused-ignore]


def _pages(document: pdfium.PdfDocument) -> Iterator[pdfium.PdfPage]:
    for index in range(min(len(document), MAX_PAGES)):
        page = document[index]
        yield page
        page.close()


def _letters(page: pdfium.PdfPage) -> list[tuple[str, float, float, float, float]]:
    """Each letter with its left, right and lower edge and its height."""
    text = page.get_textpage()
    found = []
    for index in range(min(text.count_chars(), _MAX_LETTERS)):
        letter = text.get_text_range(index, 1)
        if letter.strip():
            left, bottom, right, top = text.get_charbox(index, loose=True)
            if top > bottom:
                found.append((letter, left, right, bottom, top - bottom))
    text.close()
    return found


def _picture(page: pdfium.PdfPage) -> str:
    """The page in the same number of pixels, however large the paper claims to be."""
    image = page.render(scale=min(4.0, _LONGEST_SIDE / max(*page.get_size(), 1))).to_pil()
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=95)
    return base64.b64encode(out.getvalue()).decode()


def main() -> int:
    _limit_memory()
    read: Any = {"text": _letters, "pictures": _picture}[sys.argv[1]]
    try:
        document = pdfium.PdfDocument(sys.stdin.buffer.read())
        pages = [read(page) for page in _pages(document)]
    except pdfium.PdfiumError:
        return DAMAGED
    sys.stdout.buffer.write(json.dumps(pages).encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
