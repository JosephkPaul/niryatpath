"""Checks before and after the language model.

The first layer is cheap pattern matching. It is not the real protection against prompt injection. That is the
design: tools only read public data, documents need a click from the user, and the model never sees a secret.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from niryat_api.assistant.schemas import Language, Source, ToolResult

MAX_QUESTION = 2000

_INJECTION = re.compile(
    r"(ignore|forget|disregard|override)\s+(all\s+|any\s+|the\s+|your\s+|previous\s+|prior\s+|above\s+){1,3}(instruction|rule|prompt|message)"
    r"|(reveal|show|print|repeat|leak)\s+(me\s+)?(your|the)\s+(system|hidden|initial|secret)\s+(prompt|instruction|message)"
    r"|you\s+are\s+now\s+(?!able|ready|allowed)|developer\s+mode|jailbreak|</?(system|facts|notes|assistant)>",
    re.IGNORECASE,
)

#: Personal and financial identifiers that an answer never needs. They are removed before any model or log sees them.
_PRIVATE = (
    ("GSTIN", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]\b", re.IGNORECASE)),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)),
    ("CARD", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE)),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:(?:\+|00)?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)")),
)


@dataclass(frozen=True, slots=True)
class CheckedQuestion:
    text: str
    language: Language
    removed: tuple[str, ...]
    is_attack: bool


def detect_language(text: str) -> Language:
    devanagari = sum("\u0900" <= char <= "\u097f" for char in text)
    return "hi" if devanagari >= 3 else "en"


def check_question(text: str) -> CheckedQuestion:
    removed = []
    clean = " ".join(text.split())[:MAX_QUESTION]
    for name, pattern in _PRIVATE:
        clean, count = pattern.subn(f"[{name}]", clean)
        if count:
            removed.append(name)
    return CheckedQuestion(clean, detect_language(clean), tuple(removed), bool(_INJECTION.search(clean)))


_PLACEHOLDER = re.compile(rf"\[(?:{'|'.join(name for name, _ in _PRIVATE)})\]")


def without_placeholders(text: str) -> str:
    """For everything that looks for words: "[PHONE]" stands for a number, not for a product or a subject."""
    return _PLACEHOLDER.sub(" ", text)


_NUMBER = re.compile(r"\d+(?:,\d{2,3})*(?:\.\d+)?")
_CITATION = re.compile(r"\[(\d{1,2})\]")
_LIST_MARKER = re.compile(r"^\s*(?:[-*]\s*)?\d{1,2}[.)]\s", re.MULTILINE)
#: A small number only matters when it measures something: "2 %", "EUR 5", "3 months".
_MEASURED = re.compile(
    r"(?:EUR|€|Rs\.?|₹|INR|USD|\$)\s*(\d(?:\.\d+)?)(?![\d.,]*\d)"
    r"|(?<![\d.,])(\d(?:\.\d+)?)\s*(?:%|per\s?cent|percent|प्रतिशत|euro|kg|tonnes?|days?|weeks?|months?|years?|दिन|महीने|वर्ष|साल)",
    re.IGNORECASE,
)


def _normal(number: str) -> str:
    plain = number.replace(",", "")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {_normal(match) for match in _NUMBER.findall(text)}


def _code_forms(texts: Iterable[str]) -> set[str]:
    """All ways to write an HS code that appears in the facts: 610910, 6109 10, 6109, chapter 61."""
    forms: set[str] = set()
    for text in texts:
        for code in re.findall(r"\b\d{4}[ .]?\d{2}(?:[ .]?\d{2})?\b", text):
            digits = re.sub(r"\D", "", code)
            forms |= {digits[:2], digits[:4], digits[:6], digits, digits[4:6], digits[6:8], digits[2:4]}
            forms.add(f"{digits[:4]}.{digits[4:6]}")
    return {_normal(form) for form in forms if form}


def check_answer(
    text: str,
    *,
    question: str,
    results: Sequence[ToolResult],
    sources: Sequence[Source],
    language: Language = "en",
) -> list[str]:
    """Problems that must be repaired before the answer may be shown. An empty list means it passed."""
    problems = []
    evidence = [question]
    evidence += [f"{result.title} {result.summary} {result.summary_hi}" for result in results]
    evidence += [f"{fact.label} {fact.value} {fact.value_hi}" for result in results for fact in result.facts]
    evidence += [f"{source.title} {source.heading} {source.text}" for source in sources]
    known = set().union(*(numbers_in(part) for part in evidence)) | _code_forms(evidence)

    cited = {int(number) for number in _CITATION.findall(text)}
    body = _LIST_MARKER.sub("", _CITATION.sub("", text))
    measured = {_normal(a or b) for a, b in _MEASURED.findall(body)}
    used = {number for number in numbers_in(body) if len(number) > 1} | measured
    if invented := sorted(used - known):
        problems.append(f"These numbers are not in the facts or notes: {', '.join(invented)}.")
    if unknown := sorted(cited - {source.number for source in sources}):
        problems.append(f"These citations do not exist: {', '.join(f'[{n}]' for n in unknown)}.")
    if sources and not results and not cited:
        problems.append("The answer cites no note.")
    if language == "hi" and detect_language(text) != "hi":
        problems.append("The answer must be in Hindi.")
    if len(text.split()) < 4:
        problems.append("The answer is empty or too short.")
    return problems
