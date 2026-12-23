"""The senses of one installation: ears, eyes and the brakes that protect them."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Request

from niryat_api.limits import TokenBucket
from niryat_api.media.reader import DocumentReader, create_reader
from niryat_api.media.speech import SpeechToText, create_speech


@dataclass
class Senses:
    """Hearing and reading keep the graphics card busy for seconds, so each user gets only so many per minute."""

    speech: SpeechToText | None
    reader: DocumentReader
    listen_limit: TokenBucket = field(default_factory=lambda: TokenBucket(per_minute=12, burst=12))
    read_limit: TokenBucket = field(default_factory=lambda: TokenBucket(per_minute=4, burst=6))


def get_senses(request: Request) -> Senses:
    """Created with the first request, so that the start of the app does not depend on them."""
    state = request.app.state
    if not hasattr(state, "senses"):
        settings = state.services.settings
        state.senses = Senses(create_speech(settings), create_reader(settings))
    senses: Senses = state.senses
    return senses


SensesDep = Annotated[Senses, Depends(get_senses)]
