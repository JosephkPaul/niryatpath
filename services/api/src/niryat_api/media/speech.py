"""Speech becomes text."""

from __future__ import annotations

import re
import unicodedata
from typing import Protocol

import httpx

from niryat_api.language import Language
from niryat_api.media.ollama import OllamaSense, sense_model
from niryat_api.media.recording import Samples, cut_silence, louder, split, write_wav
from niryat_api.media.schemas import Heard
from niryat_api.media.tamil import TamilSpeech
from niryat_api.settings import Settings


class SpeechToText(Protocol):
    async def is_available(self) -> bool: ...

    async def hear(self, samples: Samples, hint: Language) -> Heard:
        """The words in a recording. ``hint`` is the language of the app, but people may speak another one."""
        ...


def create_speech(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> SpeechToText | None:
    """The ears of this installation, or None when it has none."""
    if settings.speech == "off" or (settings.speech == "auto" and settings.llm_provider != "ollama"):
        return None
    sense = OllamaSense(settings.ollama_url, sense_model(settings, settings.speech_model), "audio", transport)
    return OllamaSpeech(sense, TamilSpeech.find(settings))


# --- the general model --------------------------------------------------------------------------------------------------

#: The hint stays soft: with it people can speak Hindi in the English app. A list of trade words made the results worse.
_SYSTEM = (
    "Transcribe the following audio exactly as spoken, in the language that is spoken. Output only the transcription"
    " text, nothing else. Write numbers in digits. The audio is most likely in {language}."
)
_PROMPT = "Transcribe this audio."
_NAMES: dict[Language, str] = {"en": "English", "hi": "Hindi", "ta": "Tamil"}
#: Enough for 30 seconds of fast Tamil, which needs the most tokens, and an end for a model that repeats itself.
_MAX_TOKENS = 700
_TIMEOUT_S = 90.0


class OllamaSpeech:
    """The model that also writes the answers. For Tamil it hands over to a model that hears Tamil much better."""

    def __init__(self, sense: OllamaSense, tamil: TamilSpeech | None = None) -> None:
        self._sense = sense
        self._tamil = tamil

    async def is_available(self) -> bool:
        return await self._sense.is_available()

    async def hear(self, samples: Samples, hint: Language) -> Heard:
        speech = cut_silence(samples)
        if not len(speech):
            return Heard(text="", language=hint)
        pieces = [louder(piece) for piece in split(speech) if len(cut_silence(piece))]
        system = _SYSTEM.format(language=_NAMES[hint])
        texts = [await self._write_down(piece, system) for piece in pieces]
        text = " ".join(filter(None, texts))
        language = language_of(text, hint)
        # The Tamil model writes nonsense for other languages, so the general model decides what is spoken.
        if text and language == "ta" and self._tamil is not None:
            text = " ".join(filter(None, [await self._tamil.write_down(piece) for piece in pieces])) or text
        return Heard(text=text, language=language)

    async def _write_down(self, piece: Samples, system: str) -> str:
        reply = await self._sense.ask(
            system, _PROMPT, [write_wav(piece)], max_tokens=_MAX_TOKENS, timeout_s=_TIMEOUT_S
        )
        return tidy(reply.text)


# --- what a model adds to the words -------------------------------------------------------------------------------------

_SCRIPTS: tuple[tuple[Language, re.Pattern[str]], ...] = (
    ("en", re.compile(r"[A-Za-z]")),
    ("hi", re.compile(r"[\u0900-\u097F]")),
    ("ta", re.compile(r"[\u0B80-\u0BFF]")),
)
_ONLY_A_NOTE = re.compile(r"[\[(<*][^\])>*]*[\])>*]\W*")
#: What a model says when it heard no words at all.
_NOTHING_HEARD = re.compile(
    r"(i['’]?m|i am|we are)? ?(very )?sorry\b.{0,80}\b(audio|recording|transcri\w+)\b.*", re.IGNORECASE
)
#: The same few letters eight times or more, without a space between them.
_STUTTER = re.compile(r"([^\W\d_]{1,12}?)\1{7,}")
#: Four times in a row is no way to speak, but a sign that the model is caught in a loop.
_LOOP = 4
_LONGEST_PHRASE = 30


def language_of(text: str, hint: Language) -> Language:
    """The language of most letters. "HS code" inside a Hindi sentence does not make it English."""
    counts = {language: len(letters.findall(text)) for language, letters in _SCRIPTS}
    best = max(counts, key=lambda language: (counts[language], language == hint))
    return best if counts[best] else hint


def tidy(text: str) -> str:
    """Only the words that were said: one line, without notes such as "[music]" and without endless repetitions."""
    text = " ".join(unicodedata.normalize("NFC", text).split())
    text = _STUTTER.sub(r"\1", text)
    return "" if _ONLY_A_NOTE.fullmatch(text) or _NOTHING_HEARD.fullmatch(text) else cut_loops(text)


def cut_loops(text: str) -> str:
    """Keeps one of a phrase that comes four times or more in a row. "Very very good" and "no, no, no" stay.

    Numbers stay as they are, because 0 0 0 0 can be a part of a code.
    """
    words = text.split()
    plain = [re.sub(r"\W+", "", word).casefold() for word in words]
    kept: list[str] = []
    at = 0
    while at < len(words):
        size, times = _loop_at(plain, at)
        phrase = plain[at : at + size]
        kept += words[at : at + size]
        at += size * times
        if times > 1 and plain[at:] == phrase[: len(plain) - at]:
            break  # the model was stopped in the middle of the phrase
    return " ".join(kept)


def _loop_at(words: list[str], at: int) -> tuple[int, int]:
    """The length of the phrase that starts here, and how often it follows itself."""
    for size in range(1, min(_LONGEST_PHRASE, (len(words) - at) // _LOOP) + 1):
        phrase = words[at : at + size]
        if any(character.isdigit() for word in phrase for character in word):
            continue
        times = 1
        while words[at + times * size : at + (times + 1) * size] == phrase:
            times += 1
        if times >= _LOOP:
            return size, times
    return 1, 1
