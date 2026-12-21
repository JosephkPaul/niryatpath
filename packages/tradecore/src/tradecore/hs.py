"""Small helpers for Harmonized System codes."""

from __future__ import annotations

import re


def digits(code: str) -> str:
    """Normalise "6109.10", "6109 10 00" and "610910" to digits only."""
    return re.sub(r"\D", "", code)


def in_range(code: str, spec: str) -> bool:
    """Match a code against ``*``, a prefix ("42") or an inclusive range of prefixes ("6101-6117")."""
    if spec == "*":
        return True
    low, _, high = spec.partition("-")
    high = high or low
    return code[: len(low)] >= low and code[: len(high)] <= high


def matches_any(code: str, specs: list[str]) -> bool:
    return any(in_range(digits(code), spec) for spec in specs)
