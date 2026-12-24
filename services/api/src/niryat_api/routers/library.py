"""The official documents that answers cite, from our own copy."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from tradecore.library import Document, load_documents, path_of

from niryat_api.deps import ServicesDep
from niryat_api.errors import NotFound

router = APIRouter(prefix="/library", tags=["library"])

#: The copies of web pages and laws come from other websites. Their text is shown, but nothing in them runs or loads.
_ONLY_TEXT = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox allow-popups allow-popups-to-escape-sandbox"


class LibraryDocument(BaseModel):
    id: str
    title: str
    publisher: str
    url: str = Field(description="The official page")
    version: str
    licence: str
    note: str = Field(
        description="What a reader has to know about this text, such as that it is not in force"
    )
    is_searched: bool = Field(description="Answers can cite it")
    is_available: bool = Field(description="We have a copy that GET /library/{document_id} returns")


def _copy(document: Document, shared: Path) -> Path | None:
    """Our copy, if there is one and its publisher lets us show it."""
    path = path_of(document, shared)
    return path if document.file and document.may_be_shown and path.is_file() else None


@router.get("")
async def documents(services: ServicesDep) -> list[LibraryDocument]:
    """Every official document behind the answers."""
    shared = services.settings.shared
    return [
        LibraryDocument(
            **document.model_dump(include={"id", "title", "publisher", "version", "licence", "note"}),
            url=document.link(),
            is_searched=document.is_searched,
            is_available=_copy(document, shared) is not None,
        )
        for document in load_documents()
    ]


@router.get("/{document_id}", response_class=FileResponse)
async def document(document_id: str, services: ServicesDep) -> FileResponse:
    """Our copy of one document. Add #page=64 (PDF) or #art_38 (web page) to open it at a cited place."""
    wanted = next((document for document in load_documents() if document.id == document_id), None)
    path = _copy(wanted, services.settings.shared) if wanted else None
    if path is None:
        raise NotFound("We have no copy of this document.")
    is_pdf = path.suffix == ".pdf"
    return FileResponse(
        path,
        media_type="application/pdf" if is_pdf else "text/html; charset=utf-8",
        headers={} if is_pdf else {"Content-Security-Policy": _ONLY_TEXT},
        filename=path.name,
        content_disposition_type="inline",
    )
