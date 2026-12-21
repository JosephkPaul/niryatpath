"""Turns facts and notes into an answer: with a language model, or with templates when there is none."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from niryat_api.assistant.prompts import WRITER, writer_message
from niryat_api.assistant.schemas import Language, Source, ToolResult, Turn


@dataclass(frozen=True)
class Material:
    """Everything a writer may use."""

    question: str
    language: Language
    results: Sequence[ToolResult]
    sources: Sequence[Source]
    history: Sequence[Turn] = ()
    asks_for_product: bool = False
    problems: Sequence[str] = field(default_factory=tuple)


class Writer(Protocol):
    def write(self, material: Material) -> AsyncIterator[str]: ...


class ModelRefusedError(RuntimeError):
    """The provider's safety system declined to answer."""


class ModelWriter:
    """``languages`` lists what the model writes well. Other languages go to the templates.

    A 7B model on a laptop writes good English, but its Hindi contains invented words. No check would notice that.
    """

    def __init__(
        self, model: BaseChatModel, languages: frozenset[Language] = frozenset({"en", "hi"})
    ) -> None:
        self._model = model
        self._languages = languages

    async def write(self, material: Material) -> AsyncIterator[str]:
        if material.language not in self._languages:
            async for word in TemplateWriter().write(material):
                yield word
            return
        message = writer_message(
            material.question,
            language=material.language,
            results=material.results,
            sources=material.sources,
            history=material.history,
            asks_for_product=material.asks_for_product,
            problems=material.problems,
        )
        async for chunk in self._model.astream([SystemMessage(WRITER), HumanMessage(message)]):
            if chunk.response_metadata.get("stop_reason") == "refusal":
                raise ModelRefusedError
            if chunk.text:
                yield chunk.text


_TEXT = {
    "en": {
        "more": "What this means",
        "not_found": (
            "I could not find this in my notes. Please ask in other words, or name a product. For a binding answer, ask a"
            " customs broker or the DGFT."
        ),
        "ask_product": "Which product do you sell? Give me its name or HS code, and I can calculate this for you.",
        "estimate": "These results are estimates until customs confirms them.",
    },
    "hi": {
        "more": "इसका मतलब (विवरण अंग्रेज़ी में)",
        "not_found": (
            "मुझे अपने नोट्स में इसका उत्तर नहीं मिला। कृपया दूसरे शब्दों में पूछें या उत्पाद का नाम लिखें। पक्के उत्तर के लिए कस्टम ब्रोकर या DGFT से पूछें।"
        ),
        "ask_product": "आप कौन सा उत्पाद बेचते हैं? नाम या HS कोड लिखें, मैं आपके लिए गणना कर दूँगा।",
        "estimate": "ये परिणाम अनुमान हैं, जब तक कस्टम इनकी पुष्टि नहीं करता।",
    },
}
_TITLES_HI = {
    "duty_savings": "EU शुल्क: आज और समझौते के तहत",
    "origin_rule": "मूल का नियम",
    "eu_requirements": "इस उत्पाद के लिए EU के नियम",
    "market_position": "EU का बाज़ार",
    "best_opportunities": "सबसे अच्छे अवसर",
}


def _shorten(text: str, limit: int) -> str:
    """Whole sentences up to a limit."""
    if len(text) <= limit:
        return text
    kept = ""
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        if kept and len(kept) + len(sentence) > limit:
            break
        kept = f"{kept} {sentence}".strip()
    return kept


class TemplateWriter:
    """Prints checked facts and the best matching notes. It cannot invent anything, so it is also the safety net."""

    async def write(self, material: Material) -> AsyncIterator[str]:
        for word in re.findall(r"\S+\s*", self.compose(material)):
            yield word

    def compose(self, material: Material) -> str:
        words = _TEXT[material.language]
        blocks = [self._result(result, material.language) for result in material.results]
        notes = material.sources[: 1 if material.results else 2]
        if notes:
            limit = 420 if material.results else 900
            # The heading is the question that a note answers. Without it, "No. There is no exemption." makes no sense.
            text = "\n\n".join(f"**{n.heading}**\n{_shorten(n.text, limit)} [{n.number}]" for n in notes)
            in_english_only = material.language == "hi" and not material.results
            blocks.append(f"**{words['more']}**\n\n{text}" if material.results or in_english_only else text)
        if not blocks:
            blocks.append(words["not_found"])
        if material.asks_for_product:
            blocks.append(words["ask_product"])
        elif any(result.tool in ("duty_savings", "origin_rule") for result in material.results):
            blocks.append(words["estimate"])
        return "\n\n".join(blocks)

    @staticmethod
    def _result(result: ToolResult, language: Language) -> str:
        title = _TITLES_HI.get(result.tool, result.title) if language == "hi" else result.title
        lines = [
            f"- {(fact.label_hi if language == 'hi' else '') or fact.label}: {fact.value}"
            for fact in result.facts
        ]
        summary = result.summary_hi if language == "hi" else result.summary
        head = [summary, ""] if summary else [f"**{title}**", ""]
        return "\n".join([*head, *lines])
