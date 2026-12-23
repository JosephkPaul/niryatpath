"""Downloads the official documents, with checksums so that a changed file is noticed at once."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Callable, Collection, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tradecore.library import Document, load_documents, path_of

#: A few at a time: these are public servers.
_AT_ONCE = 4


class ChecksumError(RuntimeError):
    """The file is not the one that this project was built from."""


def verify(document: Document, content: bytes) -> None:
    actual = hashlib.sha256(content).hexdigest()
    if actual != document.sha256:
        raise ChecksumError(
            f"The checksum of {document.file} is {actual} and not the one in the list of documents. The publisher "
            "may have changed the text: read what is new, then update the list."
        )


def checked_files(ids: Collection[str], shared: Path) -> dict[str, Path]:
    """Our copies of these documents. Each must be there and have the right checksum."""
    files: dict[str, Path] = {}
    for document in load_documents():
        if document.id not in ids:
            continue
        path = path_of(document, shared)
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing. Run: tradecore library fetch")
        verify(document, path.read_bytes())
        files[document.id] = path
    return files


def write_file(path: Path, content: bytes) -> None:
    """Nobody ever sees half a file: it gets its name when it is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-", delete=False) as file:
        temporary = Path(file.name)
        file.write(content)
    try:
        temporary.replace(path)
    except OSError:
        temporary.unlink()
        raise


def fetch_missing(
    documents: Iterable[Document], shared: Path, download: Callable[[str, str], bytes]
) -> Iterator[tuple[Document, Exception | None]]:
    """Download the files that are not there yet. ``download`` receives the address and the format.

    Existing files are never touched. A failure is returned with its document, and the others go on.
    """

    def fetch(document: Document) -> tuple[Document, Exception | None]:
        try:
            content = download(document.download or document.url.partition("#")[0], document.accept)
            verify(document, content)
            write_file(path_of(document, shared), content)
        except Exception as error:  # whatever goes wrong with one file must not stop the others
            return document, error
        return document, None

    missing = [d for d in documents if d.file and not path_of(d, shared).exists()]
    with ThreadPoolExecutor(max_workers=_AT_ONCE) as pool:
        yield from pool.map(fetch, missing)
