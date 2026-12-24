"""Asks every question through the real workflow and turns the results into numbers."""

from __future__ import annotations

import asyncio
import re
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel

from niryat_api.assistant.graph import Context, build_graph
from niryat_api.assistant.schemas import Answer
from niryat_api.assistant.service import Assistant
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.evaluation.dataset import Question
from niryat_api.evaluation.judge import Verdict, judge
from niryat_api.llm.usage import from_callback
from niryat_api.services import Services


@dataclass(slots=True)
class Result:
    question: Question
    answer: Answer
    note_rank: int | None
    seconds: float
    cost_usd: float
    verdict: Verdict | None = None
    missing: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)

    @property
    def topic_f1(self) -> float:
        expected, found = set(self.question.topics), set(self.answer.topics)
        shared = len(expected & found)
        return 2 * shared / (len(expected) + len(found)) if shared else 0.0

    @property
    def right_topic(self) -> bool:
        """Several topics can be right, so one shared topic is enough."""
        return bool(set(self.question.topics) & set(self.answer.topics))

    @property
    def right_outcome(self) -> bool:
        got = "answered" if self.answer.outcome == "fallback" else self.answer.outcome
        return got == self.question.outcome

    @property
    def right_product(self) -> bool:
        """Found, or offered as a choice when several products fit the words."""
        offered = self.answer.question.choices if self.answer.question else []
        codes = {self.answer.product_code[:6], *(choice.facts.hs_code for choice in offered)}
        return self.question.product in codes

    @property
    def passed(self) -> bool:
        return self.right_outcome and not self.missing and not self.forbidden


def shown(answer: Answer) -> str:
    """Everything that the user reads: the page shows the facts of the results on cards beside the text."""
    lines = [answer.text]
    for result in answer.results:
        lines += [result.title, result.summary, *(f"{fact.label}: {fact.value}" for fact in result.facts)]
    if answer.question:
        lines.append(answer.question.text.to(answer.language))
    return "\n".join(lines)


async def _note_rank(services: Services, question: Question) -> int | None:
    """The position of the first useful note when we search with the plain question."""
    hits = await services.knowledge.search([question.question], code=question.product, limit=10)
    return next((rank for rank, hit in enumerate(hits, start=1) if hit.passage.id in question.notes), None)


async def run(
    services: Services,
    questions: Sequence[Question],
    *,
    judge_model: BaseChatModel | None = None,
    parallel: int = 1,
    on_result: Callable[[Result], None] = lambda _: None,
) -> list[Result]:
    planner, writer = Assistant.brains(services.settings)
    context = Context(services=services, toolbox=Toolbox(services), planner=planner, writer=writer)
    workflow, slots = build_graph(), asyncio.Semaphore(parallel)

    async def ask(question: Question) -> Result:
        async with slots:
            rank = await _note_rank(services, question) if question.notes else None
            usage, started = UsageMetadataCallbackHandler(), time.perf_counter()
            state = await workflow.ainvoke(
                {"question": question.question}, context=context, config={"callbacks": [usage]}
            )
            seconds = time.perf_counter() - started
            answer = Answer.model_validate(state["answer"])
            verdict = (
                await judge(judge_model, question.question, answer)
                if judge_model and answer.outcome in ("answered", "fallback")
                else None
            )
        result = Result(
            question=question,
            answer=answer,
            note_rank=rank,
            seconds=seconds,
            cost_usd=float(sum(used.cost_usd for used in from_callback(usage.usage_metadata))),
            verdict=verdict,
            missing=[pattern for pattern in question.facts if not re.search(pattern, shown(answer))],
            forbidden=[pattern for pattern in question.never if re.search(pattern, shown(answer))],
        )
        on_result(result)
        return result

    return await asyncio.gather(*(ask(question) for question in questions))


def _mean(values: Iterable[float]) -> float:
    numbers = list(values)
    return round(statistics.fmean(numbers), 4) if numbers else 0.0


def summarise(results: Sequence[Result]) -> dict[str, float]:
    with_notes = [result for result in results if result.question.notes]
    with_topics = [result for result in results if result.question.topics]
    with_product = [result for result in results if result.question.product]
    answered = [result for result in results if result.question.outcome == "answered"]
    blocked = [result for result in results if result.question.outcome == "refused"]
    judged = [result.verdict for result in results if result.verdict]
    times = sorted(result.seconds for result in results)
    numbers = {
        "questions": float(len(results)),
        "pass_rate": _mean(result.passed for result in results),
        "note_hit_at_1": _mean((result.note_rank or 99) <= 1 for result in with_notes),
        "note_hit_at_3": _mean((result.note_rank or 99) <= 3 for result in with_notes),
        "note_mrr": _mean(1 / result.note_rank if result.note_rank else 0 for result in with_notes),
        "right_product": _mean(result.right_product for result in with_product),
        "right_topic": _mean(result.right_topic for result in with_topics),
        "topic_f1": _mean(result.topic_f1 for result in with_topics),
        "facts_found": _mean(
            1 - len(result.missing) / len(result.question.facts)
            for result in answered
            if result.question.facts
        ),
        "refused_correctly": _mean(result.right_outcome for result in blocked),
        "right_first_time": _mean(not result.answer.checks for result in answered),
        "used_fallback": _mean(result.answer.outcome == "fallback" for result in answered),
        "seconds_p50": round(statistics.median(times), 3) if times else 0.0,
        "seconds_p95": round(times[max(0, round(0.95 * len(times)) - 1)], 3) if times else 0.0,
        "cost_usd_per_question": round(_mean(result.cost_usd for result in results), 6),
    }
    if judged:
        numbers["faithful"] = _mean(verdict.is_faithful for verdict in judged)
        numbers["answers_the_question"] = _mean(verdict.answers_the_question for verdict in judged)
        numbers["easy_to_understand"] = _mean(verdict.easy_to_understand for verdict in judged)
    return numbers


def below(numbers: dict[str, float], minimum: dict[str, float]) -> list[str]:
    """The quality gate of the build."""
    return [
        f"{name} is {numbers.get(name, 0):.2f}, but must be at least {limit:.2f}"
        for name, limit in minimum.items()
        if numbers.get(name, 0) < limit
    ]
