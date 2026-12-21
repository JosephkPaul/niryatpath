"""Reads Annex 3-B, the product-specific rules of origin (PSR), from the official PDF."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tradecore.grid import iter_rows
from tradecore.hs import digits, in_range
from tradecore.rule_language import Requirement, parse_alternatives, tidy_rule

_CODE = r"\d{2}(?:\d{2})?(?:\.\d{2})?(?:\.\d{2})?|\d{4}(?:\.\d{2})?"
_HEAD = re.compile(rf"^(?P<a>{_CODE})(?:\s*[-–]\s*(?P<b>\d{{2}}\.\d{{2}}\.\d{{2}}|{_CODE}|\d{{2}}))?(?=\s|$)")


@dataclass(slots=True)
class OriginRule:
    """One row of Annex 3-B. ``condition`` narrows it to part of the range (e.g. "Embroidered")."""

    hs_from: str
    hs_to: str
    condition: str
    text: str
    page: int
    alternatives: list[list[Requirement]] = field(default_factory=list)
    source: str = "Annex 3-B"

    @property
    def level(self) -> int:
        """Digits at which box 6 of the statement on origin must quote the HS code."""
        return max(len(self.hs_from), len(self.hs_to))

    @property
    def rule_id(self) -> str:
        suffix = re.sub(r"[^a-z0-9]+", "-", self.condition.lower()).strip("-")[:60]
        return f"{self.hs_from}-{self.hs_to}@{self.page}" + (f"#{suffix}" if suffix else "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.rule_id,
            "hsFrom": self.hs_from,
            "hsTo": self.hs_to,
            "level": self.level,
            "condition": self.condition,
            "text": self.text,
            "source": self.source,
            "page": self.page,
            "alternatives": [[r.as_dict() for r in alternative] for alternative in self.alternatives],
        }


def _expand_end(start: str, end: str | None) -> str:
    """The annex abbreviates some range ends ("76.03-09" means 76.03 to 76.09)."""
    if not end:
        return start
    last = digits(end)
    return start[:-2] + last if len(last) == 2 and len(start) > 2 else last


def parse_psr(path: Path, first_page: int = 21, last_page: int = 113) -> Iterator[OriginRule]:
    """Walk the two-column table. Rows without a code continue, or qualify, the rule above them."""
    current: OriginRule | None = None
    group = ""
    for row in iter_rows(path, columns=2, first_page=first_page, last_page=last_page):
        left, right = row.cells
        if left.lower().startswith(("column 1", "section", "chapter")) or right.lower().startswith(
            "column 2"
        ):
            continue
        head = _HEAD.match(left)
        label = left[head.end() :].strip() if head else left
        if head:
            if current is not None:
                yield _finish(current)
            start = digits(head["a"])
            group = ""
            current = OriginRule(start, _expand_end(start, head["b"]), label, right, row.page)
        elif current is None:
            continue
        elif label.startswith("-") and not right:
            group = label.strip("- :")  # a sub-heading such as "- Others:" that is itself subdivided
        elif label.startswith("-"):
            condition = label.strip("- :")
            if label.startswith("--") and group:
                condition = f"{group}: {condition}"
            if current.text:
                yield _finish(current)
                current = OriginRule(current.hs_from, current.hs_to, condition, right, row.page)
            else:
                current.condition, current.text = condition, right
        else:
            # A row split by a page break: both halves belong to the same rule.
            current.condition = " ".join(x for x in (current.condition, label) if x)
            current.text = " ".join(x for x in (current.text, right) if x)
    if current is not None:
        yield _finish(current)


def _finish(rule: OriginRule) -> OriginRule:
    condition = re.sub(r"\s+", " ", rule.condition).strip("- :")
    rule.condition = re.sub(r"(?<=\D)\d(?=\s*$)", "", condition).strip(" -:.")
    rule.text = tidy_rule(rule.text)
    rule.alternatives = parse_alternatives(rule.text)
    return rule


def covers(rule: dict[str, Any], hs_code: str) -> bool:
    """Does a rule's HS range include this product? Ranges may mix 4- and 6-digit ends."""
    return in_range(digits(hs_code), f"{rule['hsFrom']}-{rule['hsTo']}")


def rules_for(rules: Iterable[dict[str, Any]], hs_code: str) -> list[dict[str, Any]]:
    return [rule for rule in rules if covers(rule, hs_code)]
