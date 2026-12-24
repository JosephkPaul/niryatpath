"""The official documents that answers cite, from our own copy."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from tradecore.library import copy_of, load_documents

from niryat_api.deps import ServicesDep
from niryat_api.errors import NotFound

router = APIRouter(prefix="/library", tags=["library"])

#: The copies of web pages and laws come from other websites. Their text is shown, but nothing in them runs or loads.
_ONLY_TEXT = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox allow-popups allow-popups-to-escape-sandbox"


class LibraryDocument(BaseModel):
    id: str
    kind: Literal["agreement", "eu-law", "guidance", "india", "table"]
    name: str = Field(description="Short, for a list")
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
    is_pdf: bool = Field(description="Our copy is a PDF file, not a web page")


@router.get("")
async def documents(services: ServicesDep) -> list[LibraryDocument]:
    """Every official document behind the answers."""
    shared = services.settings.shared
    return [
        LibraryDocument(
            **document.model_dump(include={"id", "kind", "title", "publisher", "version", "licence", "note"}),
            name=document.name,
            url=document.link(),
            is_searched=document.is_searched,
            is_available=copy_of(document, shared) is not None,
            is_pdf=document.file.endswith(".pdf"),
        )
        for document in load_documents()
    ]


@router.get("/{document_id}", response_class=FileResponse)
async def document(document_id: str, services: ServicesDep) -> FileResponse:
    """Our copy of one document. Add #page=64 (PDF) or #art_38 (web page) to open it at a cited place."""
    wanted = next((document for document in load_documents() if document.id == document_id), None)
    path = copy_of(wanted, services.settings.shared) if wanted else None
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
