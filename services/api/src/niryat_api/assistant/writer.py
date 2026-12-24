"""Puts the results into words: with a language model, or with templates when there is none.

The page shows the facts as cards. So the text only says the answer, what it means for this user, and what was assumed.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from niryat_api.assistant.case import Case, NextQuestion, case_words
from niryat_api.assistant.prompts import WRITER, writer_message
from niryat_api.assistant.schemas import Language, Source, ToolResult, Turn
from niryat_api.assistant.wording import ANSWERS, VERDICTS, assumptions, failed_parts
from niryat_api.language import Text
from niryat_api.search.text import tokenize


@dataclass(frozen=True)
class Material:
    """Everything a writer may use."""

    question: str
    language: Language
    results: Sequence[ToolResult] = ()
    sources: Sequence[Source] = ()
    history: Sequence[Turn] = ()
    case: Case = field(default_factory=Case)
    #: The best note answers the question, and does not only share some words with it.
    note_is_clear: bool = False
    #: Fields of the case that this answer assumed for the first time.
    assumed: Sequence[str] = ()
    #: Parts of the work that did not succeed.
    failed: Sequence[str] = ()
    #: Shown below the text, so the text must not repeat it.
    next_question: NextQuestion | None = None
    #: Key of a fixed sentence, see ``wording.ANSWERS``.
    remark: str = ""
    problems: Sequence[str] = ()

    @property
    def has_content(self) -> bool:
        """Without results and notes there is nothing to explain, so no model is needed."""
        return bool(self.results or self.sources)


class Writer(Protocol):
    #: The languages that this writer writes itself.
    languages: frozenset[Language]

    def write(self, material: Material) -> AsyncIterator[str]: ...


class ModelRefusedError(RuntimeError):
    """The provider's safety system declined to answer."""


class AnswerCutOffError(RuntimeError):
    """The model reached its limit in the middle of the answer."""


#: Why a model stops too early, in the words of Claude and of Ollama.
_CUT_OFF = frozenset({"max_tokens", "model_context_window_exceeded", "length"})

#: Share of the words of an answer that its note must have.
_SAME_CONTENT = 0.5
_SENTENCE = re.compile(r"(?<=[.!?।])\s+")
EVERY_LANGUAGE: frozenset[Language] = frozenset({"en", "hi", "ta"})


def without_closing_question(text: str) -> str:
    """Models like to end with a question. The app asks its own, with answers to tap."""
    sentences = _SENTENCE.split(text.strip())
    while len(sentences) > 1 and sentences[-1].endswith("?"):
        text = text.strip().removesuffix(sentences.pop()).rstrip()
    return text


def with_basis(text: str, sources: Sequence[Source]) -> str:
    """Small models forget the citation. Code adds it, but only if one note has most words of the answer."""
    words = set(tokenize(text))
    if not words or not sources or "[" in text:
        return text
    shares = [len(words & set(tokenize(f"{s.heading} {s.text}"))) / len(words) for s in sources]
    best = max(range(len(shares)), key=shares.__getitem__)
    return f"{text} [{sources[best].number}]" if shares[best] >= _SAME_CONTENT else text


class ModelWriter:
    """``languages`` lists what the model writes well. Other languages go to the templates.

    A small model writes good English, but in Hindi and Tamil it mixes up who pays and uses words of other languages. No
    check would notice that.
    """

    def __init__(self, model: BaseChatModel, languages: frozenset[Language] = EVERY_LANGUAGE) -> None:
        self._model = model
        self.languages = languages

    async def write(self, material: Material) -> AsyncIterator[str]:
        message = writer_message(
            material.question,
            language=material.language,
            results=material.results,
            sources=material.sources,
            history=material.history,
            case=case_words(material.case),
            problems=material.problems,
        )
        reason = ""
        async for chunk in self._model.astream([SystemMessage(WRITER), HumanMessage(message)]):
            about = chunk.response_metadata
            reason = about.get("stop_reason") or about.get("done_reason") or reason
            if chunk.text:
                yield chunk.text
        if reason == "refusal":
            raise ModelRefusedError
        if reason in _CUT_OFF:
            raise AnswerCutOffError


# --- templates ----------------------------------------------------------------------------------------------------------

_MAX_NOTE = 420
#: The most useful results first. The rest is on the cards.
_SPOKEN = (
    "check_origin",
    "duty_savings",
    "landed_cost",
    "eu_requirements",
    "market_position",
    "best_opportunities",
    "origin_rule",
    "service_offer",
)


def _best_sentences(text: str, question: str, limit: int) -> str:
    """The first sentence of a note and those that share most words with the question, in the order of the note."""
    sentences = _SENTENCE.split(text.strip())
    wanted = set(tokenize(question))
    ranked = sorted(range(1, len(sentences)), key=lambda i: (-len(wanted & set(tokenize(sentences[i]))), i))
    chosen, length = {0}, len(sentences[0])
    for index in ranked[: limit - 1]:
        if length + len(sentences[index]) <= _MAX_NOTE:
            chosen.add(index)
            length += len(sentences[index])
    return " ".join(sentences[i] for i in sorted(chosen))


def _quote(text: str, question: str) -> str:
    """The paragraph of a law that shares most words with the question, and what follows as long as it is short. Nothing
    from a table, because its rows make no sense in a sentence."""
    lines = text.split("\n")
    if any(" | " in line for line in lines):
        return ""
    wanted = set(tokenize(question))
    start = max(range(len(lines)), key=lambda number: len(wanted & set(tokenize(lines[number]))))
    quote = lines[start]
    for line in lines[start + 1 :]:
        if len(quote) + len(line) >= _MAX_NOTE:
            break
        quote = f"{quote} {line}"
    return quote if len(quote) <= _MAX_NOTE else f"{quote[:_MAX_NOTE].rpartition(' ')[0]} …"


def _official(law: Source, material: Material) -> str:
    """The place in the official text, with its words if no note says them or if the question names the place."""
    place = f"{ANSWERS['official_text'].to(material.language)}: {law.title}, {law.place}"
    is_named = law.place.split(",")[0].lower() in material.question.lower()
    quote = _quote(law.text, material.question) if is_named or law is material.sources[0] else ""
    return f"{place}{f': “{quote}”' if quote else ''} [{law.number}]"


def _summary(result: ToolResult) -> Text:
    return Text(en=result.summary, hi=result.summary_hi, ta=result.summary_ta)


class TemplateWriter:
    """Checked sentences only. It cannot invent anything, so it is also the safety net."""

    languages = EVERY_LANGUAGE

    async def write(self, material: Material) -> AsyncIterator[str]:
        for word in re.findall(r"\S+\s*", self.compose(material)):
            yield word

    def compose(self, material: Material) -> str:
        language = material.language
        parts = [self._results(material), self._note(material)]
        if material.remark and not material.has_content:
            parts.insert(0, ANSWERS[material.remark].to(language))
        if material.failed:
            parts.append(failed_parts(material.failed).to(language))
        if assumed := assumptions(material.case, material.assumed):
            parts.append(assumed.to(language))
        return "\n\n".join(filter(None, parts)) or ANSWERS["not_found"].to(language)

    @staticmethod
    def _results(material: Material) -> str:
        """At most three sentences: the first two results, and what a verdict on origin means."""
        by_tool = {result.tool: result for result in material.results}
        if TemplateWriter._note(material):
            # The note answers the question better than one general sentence.
            by_tool.pop("origin_rule", None)
            by_tool.pop("service_offer", None)
        spoken = [by_tool[tool] for tool in _SPOKEN if tool in by_tool][:2]
        sentences = []
        for result in spoken:
            sentences.append(_summary(result))
            if result.tool == "check_origin":
                sentences.append(VERDICTS[result.data["verdict"]])
        proof = {note for result in spoken for note in result.data.get("based_on", [])}
        cited = "".join(f"[{source.number}]" for source in material.sources if source.passage_id in proof)
        return " ".join(filter(None, [*(sentence.to(material.language) for sentence in sentences), cited]))

    @staticmethod
    def _note(material: Material) -> str:
        """The note that fits best. Our notes are in English, so other languages quote it and say so."""
        only_the_rule = all(result.tool in ("origin_rule", "service_offer") for result in material.results)
        if not material.sources or (material.results and material.language != "en"):
            return ""
        is_service = any(result.tool == "service_offer" for result in material.results)
        if (is_service or not only_the_rule) and not material.note_is_clear:
            return ""  # the results are the answer
        note = material.sources[0]
        if note.kind == "law":
            return _official(note, material)
        text = _best_sentences(note.text, material.question, 2 if material.results else 4)
        law = next((source for source in material.sources if source.kind == "law"), None)
        proof = f"\n\n{_official(law, material)}" if law else ""
        # The heading is the question that a note answers. Without it, "No. There is no exemption." makes no sense.
        if material.language == "en":
            return f"**{note.heading}** {text} [{note.number}]{proof}"
        return f"{ANSWERS['in_english'].to(material.language)} “{note.heading} {text}” [{note.number}]{proof}"
