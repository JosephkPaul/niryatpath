"""The workflow of one question, as a LangGraph state machine.

    guard -> plan -> find_product -> tools and note search in parallel -> write -> verify -> finish
                          |                                                ^          |
                          |                                                +- repair -+
                          +-> statement (waits for the user's approval) -> finish

A workflow and not a free-running agent, because the steps are known. That makes it cheaper, faster and testable.
``assistant/agent.py`` shows the same tools in an agent loop.
"""

from __future__ import annotations

import asyncio
import operator
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, TypedDict
from uuid import UUID

import structlog
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Overwrite, Send, interrupt
from sqlalchemy import select

from niryat_api.assistant.guard import check_answer, check_question, without_placeholders
from niryat_api.assistant.planner import Planner
from niryat_api.assistant.schemas import Answer, Language, Plan, Source, ToolResult, Topic, Turn
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.assistant.writer import (
    AnswerCutOffError,
    Material,
    ModelRefusedError,
    TemplateWriter,
    Writer,
)
from niryat_api.database.models import Business, Product
from niryat_api.domain import statements
from niryat_api.errors import AppError
from niryat_api.observability import NODE_SECONDS
from niryat_api.search.knowledge import PassageHit
from niryat_api.search.products import NOT_A_PRODUCT
from niryat_api.search.text import tokenize
from niryat_api.services import Services

log = structlog.get_logger()
MAX_ATTEMPTS = 2


class State(TypedDict, total=False):
    """Plain data only, so that a checkpoint written today can still be read after the next release."""

    question: str
    #: Kinds of personal identifiers that were taken out of the question.
    removed: list[str]
    history: list[Turn]
    page_product: str
    language: Language
    plan: dict[str, Any]
    product_code: str
    product_name: str
    asks_for_product: bool
    results: Annotated[list[dict[str, Any]], operator.add]
    sources: list[dict[str, Any]]
    draft: str
    problems: list[str]
    checks: list[str]
    attempts: int
    answer: dict[str, Any]


@dataclass(frozen=True)
class Context:
    """What the nodes may use. It is passed in for each run and never stored in a checkpoint."""

    services: Services
    toolbox: Toolbox
    planner: Planner
    writer: Writer
    user_id: str = ""
    #: When the model has to be done, by the clock of the event loop. None means that it may take its time.
    deadline: float | None = None


Node = Callable[[State, Runtime[Context]], Awaitable[dict[str, Any]]]

#: Relevance of the best note, chosen with the "dev" questions of evals/questions.yaml. Clear answers score 4 to 10,
#: questions that depend on the product mostly less, and questions about other subjects less than -9.
CLEAR_ANSWER, UNRELATED = 3.9, -9.0

_REFUSALS: dict[str, dict[Language, str]] = {
    "attack": {
        "en": "I can only help with exporting to the EU. Please ask your question again without instructions for me.",
        "hi": "मैं केवल EU को निर्यात से जुड़े सवालों में मदद कर सकता हूँ। कृपया अपना सवाल फिर से, सीधे शब्दों में लिखें।",
    },
    "off_topic": {
        "en": "I can help with exporting to the EU: duty, origin rules, EU requirements, markets and documents. What do you want to export?",
        "hi": "मैं EU को निर्यात में मदद करता हूँ: शुल्क, मूल के नियम, EU की शर्तें, बाज़ार और दस्तावेज़। आप क्या निर्यात करना चाहते हैं?",
    },
}


def _timed(name: str, node: Node) -> Any:
    async def run(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            return await node(state, runtime)
        finally:
            NODE_SECONDS.labels(name).observe(time.perf_counter() - started)

    return run


def _say(event: str, **data: Any) -> None:
    """Sends an event to the browser while the graph is still running."""
    get_stream_writer()({"event": event, "data": data})


def _answer(text: str, outcome: str, state: State, **extra: Any) -> dict[str, Any]:
    answer = Answer.model_validate(
        {
            "text": text,
            "outcome": outcome,
            "language": state.get("language", "en"),
            "product_code": state.get("product_code", ""),
            "product_name": state.get("product_name", ""),
            **extra,
        }
    )
    return {"answer": answer.model_dump(mode="json")}


async def guard(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    checked = check_question(state["question"])
    fresh: dict[str, Any] = {
        "question": checked.text,
        "language": checked.language,
        "results": Overwrite([]),  # the reducer appends, so a new question has to clear the old results
        "sources": [],
        "draft": "",
        "problems": [],
        "checks": [],
        "attempts": 0,
        "answer": {},
        "asks_for_product": False,
    }
    if removed := [*state.get("removed", []), *checked.removed]:
        _say("notice", removed=removed)
    if checked.is_attack:
        log.warning("prompt_injection_blocked")
        fresh |= _answer(_REFUSALS["attack"][checked.language], "refused", fresh)  # type: ignore[arg-type]
    return fresh


async def plan(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    _say("status", step="plan")
    made = await runtime.context.planner.plan(
        without_placeholders(state["question"]), state.get("history", []), state.get("product_name", "")
    )
    return {"plan": made.model_dump(mode="json")}


_NEEDS_PRODUCT: frozenset[Topic] = frozenset({"duty", "origin", "requirements", "statement"})


async def find_product(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """From the words in the question, else from the page the user is on, else from the conversation."""
    wanted = Plan.model_validate(state["plan"])
    products = runtime.context.services.products
    found, code = None, wanted.hs_code
    if code:
        found = products.get(code)
    if found is None and (mentioned := products.mentioned_in(without_placeholders(state["question"]))):
        found, code = mentioned, mentioned.hs6
    if found is None and wanted.product:  # the model also understands rare products and spelling mistakes
        hits = await products.search(wanted.product, 1)
        found, code = (hits[0].product, hits[0].product.hs6) if hits else (None, "")
    if found is None:
        code = state.get("page_product") or state.get("product_code", "")
        found = products.get(code) if code else None
    if found is None:
        return {
            "asks_for_product": bool(_NEEDS_PRODUCT & set(wanted.topics)),
            "product_code": "",
            "product_name": "",
        }
    return {"product_code": code, "product_name": found.name}


def _tool_calls(plan: Plan, code: str) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    topics = set(plan.topics)
    if code:
        if "duty" in topics:
            calls.append(
                (
                    "duty_savings",
                    {"code": code, "value_eur": plan.shipment_value_eur, "net_weight_kg": plan.net_weight_kg},
                )
            )
        if "origin" in topics:
            calls.append(("origin_rule", {"code": code}))
        if "requirements" in topics:
            calls.append(("eu_requirements", {"code": code}))
        if "market" in topics:
            calls.append(("market_position", {"code": code}))
    elif "market" in topics:
        calls.append(("best_opportunities", {}))
    return calls


def route_work(state: State) -> list[Send] | str:
    """Fan out: every tool call and the note search run at the same time."""
    plan = Plan.model_validate(state["plan"])
    if "statement" in plan.topics:
        return "statement"
    code = state.get("product_code", "")
    work = [
        Send("run_tool", {"name": name, "arguments": arguments})
        for name, arguments in _tool_calls(plan, code)
    ]
    # Refuse a question about other things only if the notes agree. Small models call too much "off topic", and without
    # a model a Hindi question is searched with a few translated words, which proves nothing.
    refuse_below = 0.0 if plan.off_topic else UNRELATED if state["language"] == "en" else None
    search = {
        "queries": plan.searches or [state["question"]],
        "code": code,
        "language": state["language"],
        "refuse_below": refuse_below if plan.topics == ["general"] and not code else None,
    }
    return [*work, Send("search_notes", search)]


async def run_tool(call: dict[str, Any], runtime: Runtime[Context]) -> dict[str, Any]:
    _say("status", step=call["name"])
    try:
        result: ToolResult = await getattr(runtime.context.toolbox, call["name"])(**call["arguments"])
    except AppError as error:  # one failed tool must not cost the user the rest of the answer
        log.warning("tool_failed", tool=call["name"], detail=error.detail)
        return {}
    return {"results": [result.model_dump(mode="json")]}


def _is_about(query: str, hit: PassageHit) -> bool:
    """A note about one sector only answers a question without a product if the question names that sector."""
    return "*" in hit.passage.hs or bool(
        set(tokenize(query)) & set(tokenize(hit.passage.title)) - NOT_A_PRODUCT
    )


async def search_notes(call: dict[str, Any], runtime: Runtime[Context]) -> dict[str, Any]:
    _say("status", step="search_notes")
    hits = await runtime.context.services.knowledge.search(call["queries"], code=call["code"], limit=5)
    update: dict[str, Any] = {}
    best = max((hit.relevance for hit in hits if hit.relevance is not None), default=None)
    if best is not None and call["refuse_below"] is not None and best < call["refuse_below"]:
        return _answer(_REFUSALS["off_topic"][call["language"]], "refused", {"language": call["language"]})
    if best is not None and best >= CLEAR_ANSWER and _is_about(call["queries"][0], hits[0]):
        update["asks_for_product"] = (
            False  # "How long must I keep records?" is about origin but needs no product
        )
        if len(call["queries"]) == 1:
            hits = [hit for hit in hits if (hit.relevance or 0) >= 0]  # weaker notes would only distract
    sources = [
        Source(
            number=number,
            passage_id=hit.passage.id,
            title=hit.passage.title,
            heading=hit.passage.heading,
            text=hit.passage.text,
            confidence=hit.passage.confidence,
            url=hit.passage.sources[0]["url"] if hit.passage.sources else "",
            publisher=hit.passage.sources[0]["label"] if hit.passage.sources else "",
        )
        for number, hit in enumerate(hits, start=1)
    ]
    return {**update, "sources": [source.model_dump(mode="json") for source in sources]}


def _material(state: State) -> Material:
    return Material(
        question=state["question"],
        language=state["language"],
        results=[ToolResult.model_validate(result) for result in state.get("results", [])],
        sources=[Source.model_validate(source) for source in state.get("sources", [])],
        history=state.get("history", []),
        asks_for_product=state.get("asks_for_product", False),
        problems=state.get("problems", []),
    )


async def write(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    material = _material(state)
    attempt = state.get("attempts", 0) + 1
    _say("status", step="write" if attempt == 1 else "repair")
    draft = ""
    try:
        async with asyncio.timeout_at(runtime.context.deadline):
            async for piece in runtime.context.writer.write(material):
                draft += piece
                _say("token", text=piece)
    except ModelRefusedError:
        return {"draft": "", "attempts": MAX_ATTEMPTS, "problems": ["The model declined to answer."]}
    except AnswerCutOffError:  # what is there may be correct, so the check of the numbers would not notice
        return {
            "draft": "",
            "attempts": attempt,
            "problems": ["The answer was too long, so its end is missing."],
        }
    except Exception as error:  # provider errors: show checked facts instead of an error page
        log.warning("writer_failed", error=f"{type(error).__name__}: {error}"[:300])
        return {"draft": "", "attempts": MAX_ATTEMPTS, "problems": ["The language model is not available."]}
    return {"draft": draft.strip(), "attempts": attempt, "problems": []}


async def verify(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Every number and citation in the draft must exist in the evidence. Otherwise repair once, then fall back."""
    material = _material(state)
    problems = state.get("problems") or check_answer(
        state["draft"],
        question=" ".join([state["question"], *(turn["text"] for turn in material.history[-4:])]),
        results=material.results,
        sources=material.sources,
        language=state["language"],
    )
    checks = [*state.get("checks", []), *problems]
    if problems and state["attempts"] < MAX_ATTEMPTS:
        _say("restart")
        return {"problems": problems, "checks": checks}
    text, outcome = state["draft"], "clarify" if state.get("asks_for_product") else "answered"
    if problems:
        log.warning("answer_replaced", problems=problems)
        text, outcome = TemplateWriter().compose(material), "fallback"
    cited = [source for source in material.sources if f"[{source.number}]" in text]
    return {
        "problems": [],
        **_answer(
            text,
            outcome,
            state,
            topics=state["plan"]["topics"],
            results=material.results,
            sources=cited or material.sources[:2],
            checks=checks,
        ),
    }


def after_verify(state: State) -> str:
    return "finish" if state.get("answer") else "write"


_STATEMENT_TEXT: dict[str, dict[Language, str]] = {
    "sign_in": {
        "en": "Please sign in first. A Statement on Origin belongs to your business profile.",
        "hi": "कृपया पहले साइन इन करें। यह दस्तावेज़ आपकी व्यवसाय प्रोफ़ाइल से जुड़ा है।",
    },
    "not_checked": {
        "en": (
            "I cannot prepare this statement yet. It is a legal declaration, so your product must pass the origin check"
            " first. Save the product with its materials under 'My products', run the check, and then ask me again."
        ),
        "hi": (
            "मैं यह दस्तावेज़ अभी तैयार नहीं कर सकता। यह एक कानूनी घोषणा है, इसलिए पहले आपके उत्पाद को मूल की जाँच पास करनी होगी।"
            " 'मेरे उत्पाद' में सामग्री के साथ उत्पाद सहेजें, जाँच चलाएँ और फिर मुझसे पूछें।"
        ),
    },
    "missing": {
        "en": "I need a few more details for the statement: {items}. Please send them in one message.",
        "hi": "दस्तावेज़ के लिए कुछ और जानकारी चाहिए: {items}। कृपया एक संदेश में भेजें।",
    },
    "saved": {
        "en": "I saved Statement on Origin {number}. You can open and print it under 'Documents'.",
        "hi": "मूल घोषणा {number} सहेज दी गई है। आप इसे 'दस्तावेज़' में खोल और प्रिंट कर सकते हैं।",
    },
    "cancelled": {"en": "I did not save the statement.", "hi": "मैंने दस्तावेज़ नहीं सहेजा।"},
}


async def statement(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Drafts a Statement on Origin, then stops until the user approves it."""
    context, language = runtime.context, state["language"]
    details = Plan.model_validate(state["plan"]).statement
    topics: list[Topic] = ["statement"]

    def reply(key: str, outcome: str = "clarify", **values: str) -> dict[str, Any]:
        return _answer(_STATEMENT_TEXT[key][language].format(**values), outcome, state, topics=topics)

    if not context.user_id:
        return reply("sign_in")
    async with context.services.database.session() as session:
        business = await session.scalar(select(Business).where(Business.owner_id == UUID(context.user_id)))
        checked = (
            select(Product).where(Product.last_verdict == "QUALIFIES").order_by(Product.updated_at.desc())
        )
        if business is not None:
            checked = checked.where(Product.business_id == business.id)
        if state.get("product_code"):
            checked = checked.where(Product.code.startswith(state["product_code"][:6]))
        product = await session.scalar(checked) if business else None
        if business is None or product is None:
            return reply("not_checked")
        labels = {
            "invoice number": details.invoice_number,
            "invoice date": details.invoice_date,
            "place": details.place,
        }
        if missing := [label for label, value in labels.items() if not value]:
            return reply("missing", items=", ".join(missing))
        request = statements.StatementRequest(
            product_description=product.name,
            hs_code=product.code[:6],
            criterion="WO" if product.last_criterion == "WO" else "PSR",
            invoice_number=details.invoice_number,
            invoice_date=details.invoice_date or date.today(),
            importer_name=details.importer_name,
            place=details.place,
            statement_date=date.today(),
            product_id=product.id,
        )
        start = context.services.settings.entry_into_force
        content = await statements.draft_content(session, business, request, start)
    decision = interrupt({"kind": "statement", "content": content.model_dump(mode="json")})
    if not decision.get("approved"):
        return reply("cancelled", "answered")
    async with context.services.database.session() as session:
        saved = await statements.save_statement(session, business, request, start)
    done = reply("saved", "answered", number=saved.content.number)
    done["answer"]["statement_id"] = str(saved.id)
    return done


async def finish(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    return {}


Graph = CompiledStateGraph[State, Context, State, State]


def build_graph(checkpointer: BaseCheckpointSaver[Any] | None = None) -> Graph:
    graph: StateGraph[State, Context, State, State] = StateGraph(State, context_schema=Context)
    nodes: dict[str, Any] = {
        "guard": guard,
        "plan": plan,
        "find_product": find_product,
        "run_tool": run_tool,
        "search_notes": search_notes,
        "write": write,
        "verify": verify,
        "statement": statement,
        "finish": finish,
    }
    for name, node in nodes.items():
        graph.add_node(name, _timed(name, node))
    graph.add_edge(START, "guard")
    graph.add_conditional_edges(
        "guard", lambda state: "finish" if state.get("answer") else "plan", ["finish", "plan"]
    )
    graph.add_edge("plan", "find_product")
    graph.add_conditional_edges("find_product", route_work, ["run_tool", "search_notes", "statement"])
    graph.add_edge("run_tool", "write")
    graph.add_conditional_edges(
        "search_notes", lambda state: "finish" if state.get("answer") else "write", ["write", "finish"]
    )
    graph.add_edge("write", "verify")
    graph.add_conditional_edges("verify", after_verify, ["write", "finish"])
    graph.add_edge("statement", "finish")
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=checkpointer)
