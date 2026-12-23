"""Opens photos of strangers: everything happens in memory, with limits, and nothing is kept."""

from __future__ import annotations

import io
from typing import Literal

from PIL import Image, ImageOps

from niryat_api.errors import TooLarge, Unprocessable, UnsupportedType
from niryat_api.media.strips import Picture, prepare

#: The longest side of a page in pixels. That is enough for small print.
_LONGEST_SIDE = 2600
#: A small file can hold a picture that fills the memory. 50 megapixels are more than the camera of a phone takes.
_MAX_PIXELS = 50_000_000
_FORMATS = ("JPEG", "PNG", "WEBP")

FileKind = Literal["pdf", "picture"]


def kind_of(data: bytes) -> FileKind:
    """Looks at the first bytes. The name and the type that a browser sends can be wrong."""
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if (
        data[:3] == b"\xff\xd8\xff"
        or data[:8] == b"\x89PNG\r\n\x1a\n"
        or (data[:4], data[8:12]) == (b"RIFF", b"WEBP")
    ):
        return "picture"
    raise UnsupportedType("Please choose a photo (JPG, PNG or WebP) or a PDF file.")


# --- pictures -----------------------------------------------------------------------------------------------------------


def open_picture(data: bytes) -> Picture:
    """A photo as the model gets it: upright, not too large, and without the place and time that phones add."""
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            if image.width * image.height > _MAX_PIXELS:
                raise TooLarge("This picture has too many pixels. Please take it with a lower resolution.")
            image.draft("RGB", (_LONGEST_SIDE, _LONGEST_SIDE))  # a JPEG can be opened in a smaller size
            return _prepared(ImageOps.exif_transpose(image))
    except Image.DecompressionBombError as error:
        raise TooLarge("This picture has too many pixels. Please take it with a lower resolution.") from error
    except (OSError, SyntaxError, ValueError, EOFError) as error:
        raise Unprocessable("This picture is damaged. Please take it again.") from error


def _prepared(image: Image.Image) -> Picture:
    image.thumbnail((_LONGEST_SIDE, _LONGEST_SIDE), Image.Resampling.LANCZOS)
    if image.has_transparency_data:
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image.convert("RGBA"))
    return prepare(image.convert("RGB"))
