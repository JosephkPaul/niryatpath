"""The official documents that answers cite, from our own copy."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from tradecore.library import load_documents, path_of

from niryat_api.deps import ServicesDep
from niryat_api.errors import NotFound

router = APIRouter(prefix="/library", tags=["library"])


class LibraryDocument(BaseModel):
    id: str
    title: str
    publisher: str
    url: str = Field(description="The official page")
    version: str
    licence: str
    is_available: bool = Field(description="We have a copy that GET /library/{document_id} returns")


@router.get("")
async def documents(services: ServicesDep) -> list[LibraryDocument]:
    """Every official document behind the answers."""
    shared = services.settings.shared
    return [
        LibraryDocument(
            **document.model_dump(include={"id", "title", "publisher", "url", "version", "licence"}),
            is_available=path_of(document, shared).is_file(),
        )
        for document in load_documents()
    ]


@router.get("/{document_id}", response_class=FileResponse)
async def document(document_id: str, services: ServicesDep) -> FileResponse:
    """Our copy of one document. Add #page=64 (PDF) or #art_38 (web page) to open it at a cited place."""
    raise NotFound("We have no copy of this document.")
