"""The questions of ``evals/questions.yaml``, from the wheel or from a git clone."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml


def load_questions() -> list[dict[str, Any]]:
    from tradecore.reference import data_dir

    packaged = Path(str(files("niryat_lakehouse"))) / "questions.yaml"
    path = packaged if packaged.is_file() else data_dir().parent / "evals" / "questions.yaml"
    questions: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return questions
