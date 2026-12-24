"""EU rules for a product, with an honest view of what already applies."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel
from tradecore.compliance import requirements_for


class RequirementInfo(BaseModel):
    id: str
    title: str
    severity: str
    who: str
    stage: str
    applies_from: date | None
    is_upcoming: bool
    summary: str
    evidence: list[str]
    source_label: str
    source_url: str


def checklist(code: str, today: date) -> list[RequirementInfo]:
    return [
        RequirementInfo(
            id=rule.id,
            title=rule.title,
            severity=rule.severity.value,
            who=rule.who,
            stage=rule.stage,
            applies_from=rule.applies_from,
            is_upcoming=rule.is_upcoming(today),
            summary=rule.summary,
            evidence=rule.evidence,
            source_label=rule.source.label,
            source_url=rule.source.url,
        )
        for rule in requirements_for(code)
    ]
