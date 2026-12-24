"""What the nodes of the workflow share: the state of one message, the tools they may use, and how they report."""

from __future__ import annotations

import operator
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.config import get_stream_writer
from langgraph.types import Overwrite

from niryat_api.assistant.case import Case, NextQuestion, Step, Topic
from niryat_api.assistant.planner import Planner
from niryat_api.assistant.schemas import Answer, Language, Source, ToolResult, Turn
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.assistant.writer import Writer
from niryat_api.language import Text
from niryat_api.services import Services


def join_steps(known: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A step with the same id replaces the earlier one and keeps its place."""
    steps = {step["id"]: step for step in known}
    return list((steps | {step["id"]: step for step in new}).values())


def join_case(known: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Tools run at the same time, and each of them adds only the fields that it found out."""
    return known | new | {"known_from": known.get("known_from", {}) | new.get("known_from", {})}


class State(TypedDict, total=False):
    """Plain data only, so that a checkpoint written today can still be read after the next release."""

    # What came in
    question: str  # without personal identifiers
    removed: list[str]  # kinds of personal identifiers that were taken out of the question
    told: dict[
        str, Any
    ]  # numbers for the case that were taken out too: the IEC, and an invoice number like a phone number
    language: Language
    history: list[Turn]
    page_product: str
    facts: dict[str, Any] | None  # from a tap or a document
    facts_from: Literal["tapped", "shown"]
    topic: Topic | None
    asked: dict[str, Any] | None  # the question that the last answer ended with
    last_topics: list[Topic]

    # What the workflow finds out
    said: dict[
        str, Any
    ]  # facts that were read before the planner: a reply, or numbers that must not reach a prompt
    is_answered: bool  # the reply needs no planner
    case: Annotated[dict[str, Any], join_case]
    topics: list[Topic]
    searches: list[str]
    off_topic: bool
    results: Annotated[list[dict[str, Any]], operator.add]
    questions: Annotated[list[dict[str, Any]], operator.add]
    assumed: Annotated[list[str], operator.add]
    failed: Annotated[list[str], operator.add]
    steps: Annotated[list[dict[str, Any]], join_steps]
    sources: list[dict[str, Any]]
    note_is_enough: bool  # a note answers the question for every product
    notes_are_weak: bool  # no note fits the question well
    remark: str  # key of a sentence in ``wording.ANSWERS``
    draft: str
    problems: list[str]
    checks: list[str]
    attempts: int
    answer: dict[str, Any]


def empty() -> dict[str, Any]:
    """A new message has to clear what the last one left in the checkpoint. Reducers would add to it."""
    return {
        "said": {},
        "is_answered": False,
        "topics": [],
        "searches": [],
        "off_topic": False,
        "results": Overwrite([]),
        "questions": Overwrite([]),
        "assumed": Overwrite([]),
        "failed": Overwrite([]),
        "steps": Overwrite([]),
        "sources": [],
        "note_is_enough": False,
        "notes_are_weak": False,
        "remark": "",
        "draft": "",
        "problems": [],
        "checks": [],
        "attempts": 0,
        "answer": {},
    }


@dataclass(frozen=True)
class Context:
    """What the nodes may use. It is passed in for each run and never stored in a checkpoint."""

    services: Services
    toolbox: Toolbox
    planner: Planner
    writer: Writer
    user_id: str = ""
    is_guest: bool = False
    #: When the model has to be done, by the clock of the event loop. None means that it may take its time.
    deadline: float | None = None


# --- reading the state --------------------------------------------------------------------------------------------------

#: The order of the cards, whichever tool was faster.
_ORDER = (
    "duty_savings",
    "check_origin",
    "origin_rule",
    "landed_cost",
    "eu_requirements",
    "market_position",
    "best_opportunities",
    "service_offer",
)
#: Only one question is asked. Without the product nothing else can be answered.
_FIRST_QUESTIONS = ("product",)


def case_of(state: State) -> Case:
    return Case.model_validate(state.get("case") or {})


def results_of(state: State) -> list[ToolResult]:
    results = [ToolResult.model_validate(result) for result in state.get("results", [])]
    return sorted(results, key=lambda result: _ORDER.index(result.tool))


def sources_of(state: State) -> list[Source]:
    return [Source.model_validate(source) for source in state.get("sources", [])]


def asked_in(state: State) -> NextQuestion | None:
    """The question that was open when the message came."""
    asked = state.get("asked")
    return NextQuestion.model_validate(asked) if asked else None


def question_of(state: State) -> NextQuestion | None:
    """The one question for the end of the answer."""
    questions = [NextQuestion.model_validate(question) for question in state.get("questions", [])]
    if state.get("note_is_enough"):
        # The note answers without a product. If the user named one, it is still good to know which one it is.
        questions = [question for question in questions if question.id != "product" or question.choices]
    questions.sort(key=lambda question: question.id not in _FIRST_QUESTIONS)
    return questions[0] if questions else None


# --- reporting ----------------------------------------------------------------------------------------------------------


def say(event: str, **data: Any) -> None:
    """Sends an event to the browser while the graph is still running."""
    get_stream_writer()({"event": event, "data": data})


def step(id_: str, text: Text, state: Literal["active", "done", "failed"] = "done") -> dict[str, Any]:
    """Shows a line about the work, and returns it for the answer."""
    line = Step(id=id_, state=state, text=text).model_dump(mode="json")
    say("step", **line)
    return line


def plain(models: Iterable[Any]) -> list[dict[str, Any]]:
    return [model.model_dump(mode="json") for model in models]


def answer(text: str, outcome: str, state: State, **extra: Any) -> dict[str, Any]:
    """The update that ends the workflow. ``finish`` adds the case, the steps and the suggestions."""
    made = Answer.model_validate(
        {
            "text": text,
            "outcome": outcome,
            "language": state.get("language", "en"),
            "topics": state.get("topics", []),
            **extra,
        }
    )
    return {"answer": made.model_dump(mode="json")}


def names_of(case: Case) -> dict[str, str]:
    return {"product_code": case.hs_code, "product_name": case.product_name.en or case.product}


def without(topics: Sequence[Topic], *names: Topic) -> list[Topic]:
    return [topic for topic in topics if topic not in names]
