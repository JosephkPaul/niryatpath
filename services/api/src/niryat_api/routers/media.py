"""Speech and documents: the user talks or shows a paper instead of typing."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Request, UploadFile
from fastapi.params import Query

from niryat_api.deps import ServicesDep, UserDep
from niryat_api.errors import LimitReached, ServiceUnavailable
from niryat_api.language import Language
from niryat_api.llm.local import LocalModel
from niryat_api.media.recording import MAX_BYTES, MAX_SECONDS, read_wav
from niryat_api.media.schemas import Abilities, DocumentReading, Heard
from niryat_api.media.senses import SensesDep
from niryat_api.media.upload import UploadRoute, body_of
from niryat_api.settings import Settings

router = APIRouter(prefix="/assistant", tags=["assistant"])
_uploads = APIRouter(route_class=UploadRoute)


async def _has_model(settings: Settings) -> bool:
    return settings.llm_provider != "offline" and await LocalModel(settings).is_ready()


async def _no() -> bool:
    return False


@router.get("/abilities")
async def abilities(services: ServicesDep, senses: SensesDep) -> Abilities:
    """What this installation can hear and read."""
    voice, photos, model = await asyncio.gather(
        senses.speech.is_available() if senses.speech else _no(),
        senses.reader.reads_photos(),
        _has_model(services.settings),
    )
    return Abilities(voice=voice, photos=photos, documents=True, model=model)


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
    senses: SensesDep,
    language: Annotated[Language, Query(description="Of the app. It is a hint, not a limit")] = "en",
) -> Heard:
    """Writes down speech: WAV, 16 bit, mono, 16 kHz, at most 60 seconds. The recording is not kept."""
    if not senses.listen_limit.allow(str(user.id)):
        raise LimitReached("That was a lot of talking. Please wait a minute, or type your question.")
    if senses.speech is None or not await senses.speech.is_available():
        raise ServiceUnavailable("This installation cannot hear yet. Please type your question.")
    too_long = f"Please speak for at most {MAX_SECONDS} seconds at a time."
    return await senses.speech.hear(read_wav(await body_of(request, MAX_BYTES, too_long)), language)


@_uploads.post("/read")
async def read(file: UploadFile, user: UserDep, senses: SensesDep) -> DocumentReading:
    """Finds the facts in a PDF, a scan or a photo. The file is not kept."""
    if not senses.read_limit.allow(str(user.id)):
        raise LimitReached("These were many documents at once. Please wait a minute and try again.")
    return await senses.reader.read(await file.read())


router.include_router(_uploads)
