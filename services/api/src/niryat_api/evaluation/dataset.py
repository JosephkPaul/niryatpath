"""Questions with checked answers, from ``evals/questions.yaml``."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, TypeAdapter, field_validator

from niryat_api.assistant.schemas import Topic

Split = Literal["dev", "test"]


class Question(BaseModel):
    id: str
    question: str
    split: Split = "dev"
    topics: list[Topic] = Field(default_factory=list)
    product: str = ""
    notes: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)
    never: list[str] = Field(default_factory=list)
    outcome: Literal["answered", "clarify", "refused"] = "answered"

    @field_validator("facts", "never")
    @classmethod
    def _must_be_a_pattern(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            re.compile(pattern)
        return patterns


def load_questions(path: Path, split: Split | None = None) -> list[Question]:
    questions = TypeAdapter(list[Question]).validate_python(yaml.safe_load(path.read_text(encoding="utf-8")))
    if len({question.id for question in questions}) != len(questions):
        raise ValueError("Two questions have the same id.")
    return [question for question in questions if split is None or question.split == split]
