"""Recordings: checks the format, cuts silence and splits long ones, before a model spends time on them."""

from __future__ import annotations

import io
import wave

import numpy as np
from numpy.typing import NDArray

from niryat_api.errors import TooLarge, Unprocessable

Samples = NDArray[np.int16]

RATE = 16_000
MAX_SECONDS = 60
#: One second more than allowed, because browsers round the length of a recording up. 4 kB are left for the header.
MAX_BYTES = (MAX_SECONDS + 1) * RATE * 2 + 4096

_FRAME = RATE // 50  # 20 milliseconds
#: The model needs a moment of silence around the words. Less makes it lose the first and the last ones.
_MARGIN = RATE // 2
#: Fewer loud frames than this are a click or a cough, not a word.
_SHORTEST_WORD = 5
#: Some microphones are very quiet, and the model hears them well. Only digital silence is below this.
_QUIETEST_VOICE = 8.0
#: The model hears 30 seconds at most. The split looks for a pause in the last part before that.
_LONGEST_PIECE = 28 * RATE
_EARLIEST_SPLIT = 16 * RATE
_PAUSE_FRAMES = 15
#: Half of the highest level that 16 bits can hold.
_FULL_VOLUME = 16_000


def read_wav(data: bytes) -> Samples:
    """The samples of a recording in the one format that the web app sends."""
    try:
        with wave.open(io.BytesIO(data)) as recording:
            kind = (recording.getnchannels(), recording.getsampwidth(), recording.getframerate())
            sound = recording.readframes(recording.getnframes())
    except (wave.Error, EOFError) as error:
        raise Unprocessable("This is not a WAV recording that we can read.") from error
    if kind != (1, 2, RATE):
        raise Unprocessable("Please send a WAV recording with 16 bit, one channel and 16 kHz.")
    if len(sound) > (MAX_SECONDS + 1) * RATE * 2:
        raise TooLarge(f"Please speak for at most {MAX_SECONDS} seconds at a time.")
    return np.frombuffer(sound[: len(sound) // 2 * 2], dtype="<i2").astype(np.int16)


def write_wav(samples: Samples) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(RATE)
        recording.writeframes(samples.astype("<i2").tobytes())
    return out.getvalue()


def _loudness(samples: Samples) -> NDArray[np.float64]:
    """The loudness of each 20 milliseconds. A constant offset, which cheap microphones add, does not count."""
    whole = len(samples) // _FRAME * _FRAME
    frames = samples[:whole].reshape(-1, _FRAME).astype(np.float64)
    result: NDArray[np.float64] = frames.std(axis=1)
    return result


def cut_silence(samples: Samples) -> Samples:
    """The part from the first to the last word, or nothing at all.

    A voice goes up and down, while silence, a fan or the hum of a machine stay the same. Without this check a model
    writes sentences that nobody said.
    """
    levels = _loudness(samples)
    if not len(levels):
        return samples[:0]
    background, loud = np.percentile(levels, [10, 95])
    # Without any pause the "background" is a voice too, so the limit never comes close to the loud parts.
    limit = max(_QUIETEST_VOICE, min(background * 2.5, loud / 3))
    voice = np.flatnonzero(levels > limit)
    if len(voice) < _SHORTEST_WORD or loud < background * 1.8:
        return samples[:0]
    return samples[max(0, int(voice[0]) * _FRAME - _MARGIN) : (int(voice[-1]) + 1) * _FRAME + _MARGIN]


def louder(samples: Samples) -> Samples:
    """Turns up the volume of a quiet recording. The model then gets fewer words wrong."""
    highest = max(1, int(np.abs(samples.astype(np.int32)).max(initial=0)))
    if highest >= _FULL_VOLUME:
        return samples
    return (samples.astype(np.float64) * (_FULL_VOLUME / highest)).astype(np.int16)


def split(samples: Samples) -> list[Samples]:
    """Pieces that the model can hear at once, cut where the speaker is most quiet."""
    pieces = []
    while len(samples) > _LONGEST_PIECE:
        levels = _loudness(samples[_EARLIEST_SPLIT:_LONGEST_PIECE])
        pauses = np.convolve(levels, np.ones(_PAUSE_FRAMES), "valid")
        cut = _EARLIEST_SPLIT + (int(pauses.argmin()) + _PAUSE_FRAMES // 2) * _FRAME
        pieces.append(samples[:cut])
        samples = samples[cut:]
    return [*pieces, samples]
