"""Cuts long passages into parts that make sense alone.

A legal passage has up to 1,400 characters, and often one sentence of it answers the question. The re-ranker judges the
parts, and the language model on the laptop reads only the best one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Set

from tradecore.documents.sections import split_sentences

from niryat_api.search.text import tokenize

#: Characters of the longest part. A part is a few sentences, or some rows of a table.
LONGEST = 700
GAP = "[…]"

#: Where a sentence that is longer than a whole part may end: after a comma or a semicolon in front of a word.
#: Never in front of a digit, so that "1 000" and "0,05" and "10, 11 and 12" stay whole.
_PAUSE = re.compile(r"(?<=[,;:]) (?=[^\W\d])")


def parts_of(text: str, longest: int = LONGEST) -> list[str]:
    """The parts of a passage in reading order. A part from the middle begins with what introduces it: the header of
    the table, or the words in front of the list."""
    if len(text) <= longest:
        return [text]
    parts: list[str] = []
    lines: list[str] = []
    size = 0
    lead: list[str] = []
    for line in _lines(text, longest):
        if lines and size + len(line) > longest:
            parts.append("\n".join(lines))
            lines = [*lead, GAP] if lead and lead[-1] != lines[-1] else [lines[-1]] if lead else []
            size = sum(len(kept) + 1 for kept in lines)
        lines.append(line)
        size += len(line) + 1
        lead = _lead(lead, line)
    return [*parts, "\n".join(lines)]


def best_part(text: str, words: Set[str], longest: int = LONGEST) -> str:
    """The part that shares most words with a question. The first one, if several do."""
    return max(parts_of(text, longest), key=lambda part: len(words & set(tokenize(part))))


def _lines(text: str, longest: int) -> Iterator[str]:
    """Paragraphs, items and rows. Sentences of those that are too long for one part, and pieces of long sentences."""
    for line in text.split("\n"):
        if len(line) <= longest // 2 or " | " in line:
            yield line
            continue
        for sentence in split_sentences(line):
            if len(sentence) <= longest // 2:
                yield sentence
                continue
            piece = ""
            for clause in _PAUSE.split(sentence):
                if piece and len(piece) + len(clause) > longest // 2:
                    yield piece
                    piece = clause
                else:
                    piece = f"{piece} {clause}" if piece else clause
            yield piece


def _lead(lead: list[str], line: str) -> list[str]:
    """What a later part has to repeat after this line was read."""
    if " | " in line:
        return lead if lead and " | " in lead[-1] else [line]
    if line == GAP or re.match(r"\([\w]{1,4}\) ", line):
        return lead
    return [line] if line.endswith(":") else []
