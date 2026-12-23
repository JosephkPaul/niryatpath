"""Prepares a picture for a model that sees only a limited number of details in each picture.

The model gets about as many details of a whole page as of a postage stamp, so small print becomes guesswork. In strips
of the page, one after the other, it reads nine of ten numbers right instead of four.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

#: Large enough to recognise what the picture shows.
_WHOLE = 1000
_WIDTH = 1600
#: The height of a strip compared with its width. A page of A4 with little margin gives seven strips.
_RATIO = 0.2
#: As a part of the width: a little more than one line of print.
_OVERLAP = 0.03
MAX_STRIPS = 9

_SMALL = 600
#: Letters are thinner than this many pixels in the small picture. Shadows and the edge of the table are not.
_STROKE = 13
_CONTRAST = 24
_BLANK = 0.0015
_TILE = 60
_FINE = 1200


@dataclass(frozen=True, slots=True)
class Picture:
    """All parts are JPEG files."""

    whole: bytes
    strips: list[bytes]
    #: The page lay on its side and was turned, perhaps in the wrong direction.
    was_sideways: bool = False
    looks_upside_down: bool = False


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


def _ink(image: Image.Image) -> NDArray[np.bool_]:
    """Where something is written: thin and darker than the paper around it."""
    gray = image.convert("L").resize((_SMALL, max(1, round(_SMALL * image.height / image.width))))
    paper = gray.filter(ImageFilter.MaxFilter(_STROKE)).filter(ImageFilter.MinFilter(_STROKE))
    result: NDArray[np.bool_] = np.asarray(paper, np.int16) - np.asarray(gray, np.int16) > _CONTRAST
    return result


def _span(share: NDArray[np.float64], margin: int) -> tuple[int, int]:
    """From the first to the last place with writing."""
    places = np.flatnonzero(share > 0.004)
    if not len(places):
        return 0, len(share)
    return max(0, int(places[0]) - margin), min(len(share), int(places[-1]) + 1 + margin)


def _is_sideways(ink: NDArray[np.bool_]) -> bool:
    """Lines of text are dark and light stripes. Small tiles are looked at, so that a tilted page does not matter."""
    rows = columns = 0.0
    for top in range(0, ink.shape[0] - _TILE + 1, _TILE):
        for left in range(0, ink.shape[1] - _TILE + 1, _TILE):
            tile = ink[top : top + _TILE, left : left + _TILE]
            if 0.03 < tile.mean() < 0.4:
                rows += tile.mean(axis=1).var()
                columns += tile.mean(axis=0).var()
    return bool(rows < 0.45 * columns)


def _looks_upside_down(image: Image.Image) -> bool:
    """A guess for Latin letters and digits. It is right for more than nine of ten pages, so the reader checks it.

    All letters stand on the same line, but have different heights. So the lower edge of a line of text is sharp and the
    upper one is not. Ruled lines have two sharp edges and are left out.
    """
    gray = image.convert("L").resize((_FINE, max(2, round(_FINE * image.height / image.width))))
    paper = gray.filter(ImageFilter.BoxBlur(_FINE // 80))
    ink = np.clip(np.asarray(paper, np.float64) - np.asarray(gray, np.float64) - 12, 0, None)
    blocks = ink.reshape(len(ink), -1, 50)
    ruled = (blocks > 0).mean(axis=2) > 0.9
    for _ in range(2):
        ruled = ruled | np.roll(ruled, 1, axis=0) | np.roll(ruled, -1, axis=0)
    rows = blocks.mean(axis=2)
    rows[1:-1] = (
        0.24 * rows[:-2] + 0.52 * rows[1:-1] + 0.24 * rows[2:]
    )  # wherever an edge falls between two pixels
    edges = np.where(ruled[1:] | ruled[:-1], 0, np.diff(rows, axis=0))
    return bool((np.sign(edges) * edges**2).sum() > 0)


def turned(picture: Picture) -> Picture:
    """The same picture upside down, so the last strip becomes the first."""

    def turn(part: bytes) -> bytes:
        return _jpeg(Image.open(io.BytesIO(part)).transpose(Image.Transpose.ROTATE_180))

    return Picture(turn(picture.whole), [turn(strip) for strip in reversed(picture.strips)])


def prepare(image: Image.Image) -> Picture:
    ink = _ink(image)
    # A phone that is held flat over a table often does not know where up is.
    if was_sideways := _is_sideways(ink):
        image = image.transpose(Image.Transpose.ROTATE_90)
        ink = _ink(image)
    whole = image.copy()
    whole.thumbnail((_WHOLE, _WHOLE), Image.Resampling.LANCZOS)
    top, bottom = _span(ink.mean(axis=1), 8)
    left, right = _span(ink.mean(axis=0), 12)
    scale = image.width / _SMALL
    page = image.crop(
        (int(left * scale), int(top * scale), int(right * scale), min(image.height, int(bottom * scale)))
    )
    if page.width > _WIDTH:
        page = page.resize(
            (_WIDTH, max(1, round(page.height * _WIDTH / page.width))), Image.Resampling.LANCZOS
        )
    ink = ink[top:bottom, left:right]

    count = min(MAX_STRIPS, max(1, round(page.height / (page.width * _RATIO))))
    strips = []
    shared = _OVERLAP * page.width / page.height / 2
    for index in range(count):
        first, last = max(0.0, index / count - shared), min(1.0, (index + 1) / count + shared)
        if ink[int(first * len(ink)) : max(1, int(last * len(ink)))].mean() > _BLANK:
            strips.append(
                _jpeg(page.crop((0, int(first * page.height), page.width, int(last * page.height))))
            )
    return Picture(_jpeg(whole), strips, was_sideways, _looks_upside_down(image))


def join_strips(texts: list[str]) -> str:
    """One text again. Strips overlap a little, so a line can stand in two of them, once whole and once cut off."""
    lines: list[str] = []
    for text in texts:
        new = [line.strip() for line in text.splitlines() if line.strip()]
        for line in new[:2]:
            twin = next(
                (
                    at
                    for at in range(len(lines) - 1, max(-1, len(lines) - 4), -1)
                    if _is_same(line, lines[at])
                ),
                None,
            )
            if twin is not None:
                lines[twin] = max(lines[twin], line, key=len)
                new.remove(line)
        lines += new
    return "\n".join(lines)


def _is_same(line: str, before: str) -> bool:
    return SequenceMatcher(None, line.casefold(), before.casefold(), autojunk=False).ratio() > 0.87
