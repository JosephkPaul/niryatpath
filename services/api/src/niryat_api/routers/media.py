"""Speech and documents: the user talks or shows a paper instead of typing."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Request, UploadFile
from fastapi.params import Query

from niryat_api.deps import ServicesDep, UserDep
from niryat_api.errors import ServiceUnavailable
from niryat_api.language import Language
from niryat_api.media.schemas import Abilities, DocumentReading, Heard

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/abilities")
async def abilities(services: ServicesDep) -> Abilities:
    """What this installation can hear and read."""
    return Abilities(voice=False, photos=False, documents=False, model=False)


@router.post(
    "/listen",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def listen(
    request: Request,
    user: UserDep,
    services: ServicesDep,
    language: Annotated[Language, Query(description="Of the app. It is a hint, not a limit")] = "en",
) -> Heard:
    """Writes down speech: WAV, 16 bit, mono, 16 kHz, at most 60 seconds. The recording is not kept."""
    raise ServiceUnavailable("This installation cannot hear yet. Please type your question.")


@router.post("/read")
async def read(file: UploadFile, user: UserDep, services: ServicesDep) -> DocumentReading:
    """Finds the facts in a PDF, a scan or a photo. The file is not kept."""
    raise ServiceUnavailable("This installation cannot read documents yet. Please type your question.")
