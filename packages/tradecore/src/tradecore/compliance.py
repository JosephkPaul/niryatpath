"""EU requirements that apply to a product, from ``data/knowledge/compliance.yaml``."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from functools import cache

import yaml
from pydantic import BaseModel, ConfigDict

from tradecore.hs import digits, matches_any
from tradecore.reference import data_dir


class Severity(StrEnum):
    BLOCKER = "blocker"
    IMPORTANT = "important"
    ADVICE = "advice"


class SourceRef(BaseModel):
    model_config = ConfigDict(frozen=True)
    label: str
    url: str


class Requirement(BaseModel):
    """One EU rule, in words a business owner can act on."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    title: str
    hs: list[str]
    severity: Severity
    who: str
    stage: str
    applies_from: date | None
    summary: str
    evidence: list[str]
    source: SourceRef

    def is_upcoming(self, on: date) -> bool:
        return self.applies_from is not None and self.applies_from > on


@cache
def load_requirements() -> tuple[Requirement, ...]:
    raw = yaml.safe_load((data_dir() / "knowledge" / "compliance.yaml").read_text(encoding="utf-8"))
    return tuple(Requirement.model_validate(item) for item in raw["requirements"])


_ORDER = {Severity.BLOCKER: 0, Severity.IMPORTANT: 1, Severity.ADVICE: 2}


def requirements_for(hs_code: str) -> list[Requirement]:
    """Rules for one product, the ones that can stop a shipment first and specific rules before general ones."""
    code = digits(hs_code)
    found = [r for r in load_requirements() if matches_any(code, r.hs)]
    return sorted(found, key=lambda r: (_ORDER[r.severity], "*" in r.hs, len(r.hs), r.title))
