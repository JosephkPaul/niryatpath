"""A small speech model that knows only Tamil, but knows it much better than the general model (see ADR 16)."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

import numpy as np
import structlog

from niryat_api.media.recording import RATE, Samples
from niryat_api.settings import Settings

log = structlog.get_logger()
_THREADS = 4


def _snapshot(models: Path, name: str) -> Path | None:
    """The folder of "<repository>@<revision>" in the layout of the Hugging Face cache. Nothing is downloaded."""
    repository, _, revision = name.partition("@")
    if not repository or not revision:
        return None
    folder = models / f"models--{repository.replace('/', '--')}" / "snapshots" / revision
    return folder if (folder / "config.json").is_file() else None


class TamilSpeech:
    """Runs on the processor, so it needs no space on the graphics card. Loaded when somebody speaks Tamil."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._model: Any = None
        self._lock = threading.Lock()

    @classmethod
    def find(cls, settings: Settings) -> TamilSpeech | None:
        folder = _snapshot(settings.models_dir, settings.tamil_speech_model)
        return cls(folder) if folder else None

    async def write_down(self, piece: Samples) -> str:
        """The words, or nothing if the model does not run. Then the words of the general model have to do."""
        try:
            return await asyncio.to_thread(self._recognize, piece)
        except Exception as error:  # the runtime raises many kinds of errors, and none may lose what was said
            log.warning("tamil_speech_failed", error=type(error).__name__)
            return ""

    def _recognize(self, piece: Samples) -> str:
        with self._lock:
            if self._model is None:
                self._model = self._load()
            sound = piece.astype(np.float32) / 32768
            return str(self._model.recognize(sound, sample_rate=RATE)).strip()

    def _load(self) -> Any:
        import onnx_asr
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = _THREADS
        return onnx_asr.load_model(
            "nemo-conformer-ctc",
            self._folder,
            quantization="int8",
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
