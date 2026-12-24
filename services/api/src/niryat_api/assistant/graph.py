"""The workflow of one message, as a LangGraph state machine.

    guard -> understand -> update_case -> actions and note search in parallel -> write -> verify -> finish
                                |                                                  ^         |
                                |                                                  +- repair +
                                +-> statement (waits for the user's approval) -> finish

A workflow and not a free-running agent, because the steps are known. That makes it cheaper, faster and testable.
``assistant/agent.py`` shows the same tools in an agent loop.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from typing import Any

import structlog
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Overwrite, Send
from tradecore.hs import matches_any

from niryat_api.assistant.actions import ACTIONS, Task, actions_for
from niryat_api.assistant.case import Case, CaseFacts, NextQuestion, Suggestion, Topic, case_words, merge
from niryat_api.assistant.guard import (
    check_answer,
    check_facts,
    check_question,
    complete_citations,
    without_placeholders,
)
from niryat_api.assistant.interview import ask_product, suggestions
from niryat_api.assistant.replies import (
    DETAILS,
    Reply,
    asks_something,
    is_short_reply,
    is_small_talk,
    read_reply,
)
from niryat_api.assistant.schemas import Answer, Source
from niryat_api.assistant.state import (
    Context,
    State,
    answer,
    asked_in,
    case_of,
    empty,
    names_of,
    plain,
    question_of,
    results_of,
    say,
    sources_of,
    step,
    without,
)
from niryat_api.assistant.statement import statement
from niryat_api.assistant.summaries import pretty_code
from niryat_api.assistant.understanding.facts import Reader
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.topics import wants_to_import
from niryat_api.assistant.wording import (
    ANSWERS,
    CHECKED,
    FOUND_NOTE,
    FOUND_NOTHING,
    FOUND_PRODUCT,
    PARTS,
    READ_MESSAGE,
    REFUSALS,
    SEVERAL_PRODUCTS,
    UNAVAILABLE,
    assumptions,
    noted,
)
from niryat_api.assistant.writer import (
    AnswerCutOffError,
    Material,
    ModelRefusedError,
    TemplateWriter,
    with_basis,
    without_closing_question,
)
from niryat_api.errors import AppError
from niryat_api.language import Text
from niryat_api.observability import NODE_SECONDS
from niryat_api.search.knowledge import PassageHit
from niryat_api.search.library import LawHit, LibrarySearch
from niryat_api.search.products import NOT_A_PRODUCT, ProductHit, ProductSearch
from niryat_api.search.text import tokenize

__all__ = ["Context", "Graph", "State", "build_graph"]

log = structlog.get_logger()
MAX_ATTEMPTS = 2

Node = Callable[[State, Runtime[Context]], Awaitable[dict[str, Any]]]

#: Relevance of the best note, chosen with the "dev" questions of evals/questions.yaml. Clear answers score 4 to 10,
#: questions that depend on the product mostly less, and questions about other subjects less than -9. Between -9 and -7 no
#: note was right, so there the assistant says that it does not know.
CLEAR_ANSWER, UNKNOWN, UNRELATED = 3.9, -7.0, -9.0
#: Places in the official texts that an answer may use. A small model reads slowly, and two are enough to check a note.
MAX_LAWS = 2


def _timed(name: str, node: Node) -> Any:
    async def run(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            return await node(state, runtime)
        finally:
            NODE_SECONDS.labels(name).observe(time.perf_counter() - started)

    return run


# --- what the user said -------------------------------------------------------------------------------------------------


async def guard(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """The service has taken out personal identifiers already. The command line and the evaluation come here directly."""
    asked = asked_in(state)
    checked = check_question(state.get("question", ""), state.get("language", "en"), asked)
    fresh = empty() | {"question": checked.text, "language": checked.language}
    fresh["case"] = Overwrite(case_of(state).model_dump(mode="json"))
    if removed := [*state.get("removed", []), *checked.removed]:
        say("notice", removed=removed)
    if checked.is_attack:
        log.warning("prompt_injection_blocked")
        text = REFUSALS["attack"].to(checked.language)
        return fresh | answer(text, "refused", {"language": checked.language})
    if tapped := state.get("facts"):
        fresh["facts"] = check_facts(CaseFacts.model_validate(tapped)).model_dump(mode="json")
    told = CaseFacts.model_validate(state.get("told", {}))
    said: CaseFacts = merge(_as_case(checked.facts), told, "said")
    if asked and (reply := _reply(without_placeholders(checked.text), asked, said)):
        said = merge(_as_case(said), check_facts(reply.facts), "said")
        fresh |= {"is_answered": reply.is_complete, "remark": reply.remark}
        if reply.remark == "look_it_up":
            fresh["questions"] = Overwrite(plain([asked]))
    fresh["said"] = CaseFacts.model_validate(said.model_dump()).model_dump(mode="json")
    return fresh


def _reply(words: str, asked: NextQuestion, said: CaseFacts) -> Reply | None:
    """An invoice number that looks like a phone number is no longer in the words, but it still answers the question."""
    if reply := read_reply(words, asked, date.today()):
        return reply
    message = Message(words)
    is_number = asked.id == "invoice_number" and said.invoice_number and is_short_reply(message)
    return Reply(CaseFacts()) if is_number and not asks_something(message) else None


def _as_case(facts: CaseFacts) -> Case:
    return Case.model_validate(facts.model_dump())


#: Topics that continue when somebody answers a question. "General" and "overview" are only first contacts.
_FIRST_CONTACT: tuple[Topic, ...] = ("general", "overview")


def _continued(asked: NextQuestion | None, last: Sequence[Topic]) -> list[Topic]:
    """What to work on after a tap, a document or a plain "yes": the subject of the question that it answers."""
    if "statement" in last or (asked and asked.id in DETAILS):
        return ["statement"]
    is_about_origin = asked is not None and asked.id not in {"product", "hs_code", "net_weight_kg"}
    if is_about_origin:
        return ["origin"]
    return without(last, *_FIRST_CONTACT) or ["overview"]


def _topics(planned: list[Topic], facts: CaseFacts, state: State) -> list[Topic]:
    """A short answer in own words continues the subject too, for example "T-shirts" after "How much duty?"."""
    asked, last = asked_in(state), state.get("last_topics", [])
    is_new_subject = set(planned) - {"overview", "origin", "general"}
    if asked is None or is_new_subject or asks_something(Message(state["question"])):
        return planned
    if "statement" in last and facts != CaseFacts():
        return ["statement"]
    if asked.id == "product" and (facts.product or facts.hs_code):
        return _continued(asked, last)
    return planned


async def understand(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Reads the words. A tap, a document or a clear reply to the last question needs no planner."""
    topic, asked, last = state.get("topic"), asked_in(state), state.get("last_topics", [])
    if state["remark"]:  # the reply had no fact in it, so there is nothing to work on
        return {"topics": last or ["general"]}
    if topic is not None or not state["question"] or state["is_answered"]:
        return {"topics": [topic] if topic else _continued(asked, last)}
    if asked is None and is_small_talk(Message(state["question"])):
        return {"topics": ["general"], "remark": "what_next", "is_answered": True}
    step("understand", PARTS["understand"], "active")
    words = without_placeholders(state["question"])
    plan = await runtime.context.planner.plan(words, state.get("history", []), case_of(state))
    said = merge(_as_case(CaseFacts.model_validate(state["said"])), check_facts(plan.facts), "said")
    facts = CaseFacts.model_validate(said.model_dump())
    is_reply = asked is not None and asked.id != "product" and not _is_question(state)
    if is_reply and not facts.hs_code and not Reader(words, case_of(state), date.today()).facts().product:
        # "Weaving and sewing" describes the work. A model may take it for a new product and lose the whole case.
        facts.product = ""
    update: dict[str, Any] = {
        "said": facts.model_dump(mode="json"),
        "topics": _topics(plan.topics, facts, state),
        "searches": plan.searches,
        "off_topic": plan.off_topic,
    }
    is_short = Message(state["question"]).length <= 3
    if asked and is_short and not _is_question(state) and facts == CaseFacts() and plan.topics == ["general"]:
        # "Okay", or a word that nobody understood: the question stays open.
        update |= {"remark": "not_understood", "questions": plain([asked])}
    return update


# --- the case -----------------------------------------------------------------------------------------------------------


async def _products_for(products: ProductSearch, words: str) -> list[ProductHit]:
    """One product if the words are clear, otherwise the few that fit."""
    if hits := products.mentioned(words):
        return hits
    telling = [word for word in words.split() if set(tokenize(word)) - NOT_A_PRODUCT]
    hits = await products.search(" ".join(telling) or words, 4)  # rare products and spelling mistakes
    wanted = set(tokenize(words)) - NOT_A_PRODUCT
    is_clear = bool(hits) and bool(wanted) and wanted <= set(tokenize(hits[0].product.search_text))
    return hits[:1] if is_clear else hits


async def _with_product(products: ProductSearch, case: Case) -> tuple[Case, list[ProductHit], str]:
    """The case with code and name of its product, or the products to choose from, or what is wrong with the code."""
    if case.hs_code:
        found = products.get(case.hs_code)
        if found is None:
            known_from = {name: source for name, source in case.known_from.items() if name != "hs_code"}
            nothing = {"hs_code": "", "product_name": Text(en=""), "known_from": known_from}
            return case.model_copy(update=nothing), [], "unknown_code"
    elif case.product:
        hits = await _products_for(products, case.product)
        if len(hits) != 1:
            return case, hits, "ask_product"
        found = hits[0].product
        case = merge(case, CaseFacts(hs_code=found.hs6), "found")
    else:
        return case, [], "ask_product"
    # Tamil names come with a later version of the catalogue. Until then the name is English.
    name = Text(en=found.name, hi=found.name_hi, ta=getattr(found, "name_ta", ""))
    return case.model_copy(update={"product_name": name}), [], ""


def _topics_for(case: Case, topics: list[Topic]) -> list[Topic]:
    """Whoever sells a service gets no answer about duty, origin or a statement, because there is none."""
    sells_service = bool(case.service) and not (case.product or case.hs_code)
    return ["services"] if sells_service and topics != ["general"] else topics


async def update_case(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Adds what the message said, tapped or showed, and finds the product: by code, by words, or from the page."""
    before = case_of(state)
    said, given = CaseFacts.model_validate(state["said"]), state.get("facts")
    case = before
    if given:
        case = merge(case, CaseFacts.model_validate(given), state.get("facts_from", "tapped"))
    case = merge(case, said, "said")
    page = state.get("page_product", "")
    if page and not said.service and case.product == before.product and case.hs_code == before.hs_code:
        case = merge(case, CaseFacts(hs_code=page), "found")
    topics = _topics_for(case, state["topics"])
    case, hits, problem = await _with_product(runtime.context.services.products, case)
    if len(hits) > 1 and problem == "ask_product":
        problem = "ask_which"

    steps = []
    new = [name for name in CaseFacts.model_fields if getattr(case, name) != getattr(before, name)]
    line = noted(case, new) or (READ_MESSAGE if state["question"] else None)
    if line:
        steps.append(step("understand", line))
    if case.hs_code and case.hs_code != before.hs_code:
        found = FOUND_PRODUCT.fill(name=case.product_name, code=pretty_code(case.hs_code))
        steps.append(step("product", found))
    elif len(hits) > 1:
        steps.append(step("product", SEVERAL_PRODUCTS.fill(count=str(len(hits)))))
    case_data = case.model_dump(mode="json")
    say("case", case=case_data)
    update: dict[str, Any] = {"case": Overwrite(case_data), "steps": steps, "topics": topics}
    needs_product = bool(set(topics) - {"general", "market", "services"}) or (
        "market" in topics and bool(case.product)
    )
    is_first_contact = (
        topics == ["general"] and not (case.product or case.service) and not _is_question(state)
    )
    if problem and needs_product and not state["remark"]:
        update |= {"remark": problem, "questions": plain([ask_product(hits)])}
    elif problem and is_first_contact and state["remark"] in ("", "what_next"):
        update |= {"remark": "welcome", "questions": plain([ask_product()])}
    return update


# --- the work -----------------------------------------------------------------------------------------------------------


#: The message brought nothing that the tools could work with.
_NOTHING_TO_DO = {"stopped", "not_understood", "look_it_up", "unknown_code"}


def _is_question(state: State) -> bool:
    words = state["question"]
    return bool(words) and not state["is_answered"] and asks_something(Message(words))


def _wants_notes(state: State) -> bool:
    """Notes answer questions. For a description of an export, the calculators say everything."""
    is_open = bool({"general", "services"} & set(state["topics"]))
    return _is_question(state) or (is_open and not state["is_answered"])


def _subject(state: State) -> str:
    """Services and imports have notes of their own. The many notes about exports would only distract."""
    if "services" in state["topics"]:
        return "services"
    is_import = not case_of(state).hs_code and wants_to_import(Message(state["question"]))
    return "import" if is_import else ""


def route_work(state: State) -> list[Send] | str:
    """Fan out: every action and the note search run at the same time."""
    case, topics = case_of(state), state["topics"]
    if state["remark"] in _NOTHING_TO_DO:
        return "write"
    if "statement" in topics:
        return "statement"
    names = actions_for(topics, case) if case.hs_code or not state.get("questions") else []
    work = [
        Send(
            "act", {"name": name, "case": state["case"], "topics": topics, "is_question": _is_question(state)}
        )
        for name in names
    ]
    if _wants_notes(state):
        asked = question_of(state)
        # Refuse a question about other things only if the notes agree. Small models call too much "off topic", and
        # without a model a Hindi or Tamil question is searched with a few translated words, which proves nothing.
        refuse_below = 0.0 if state["off_topic"] else UNRELATED if state["language"] == "en" else None
        search = {
            "queries": state["searches"] or [without_placeholders(state["question"])],
            "code": case.hs_code,
            "language": state["language"],
            "refuse_below": refuse_below
            if topics == ["general"] and not (case.hs_code or case.service)
            else None,
            "topic": _subject(state),
            "is_question": _is_question(state),
            "is_short": Message(state["question"]).length <= 3,
            "needs_product": asked is not None,
            "codes": [choice.facts.hs_code for choice in asked.choices] if asked else [],
        }
        work.append(Send("search_notes", search))
    return work or "write"


async def act(call: dict[str, Any], runtime: Runtime[Context]) -> dict[str, Any]:
    name = call["name"]
    step(name, PARTS[name], "active")
    try:
        task = Task(Case.model_validate(call["case"]), call["topics"], call["is_question"])
        done = await ACTIONS[name](runtime.context, task)
    except AppError as error:  # one failed tool must not cost the user the rest of the answer
        log.warning("action_failed", action=name, detail=error.detail)
        return {"failed": [name], "steps": [step(name, UNAVAILABLE.fill(part=PARTS[name]), "failed")]}
    for result in done.results:
        say("result", **result.model_dump(mode="json"))
    return {
        "results": plain(done.results),
        "questions": plain([done.question] if done.question else []),
        "case": done.found,
        "assumed": list(done.assumed),
        "steps": [step(name, done.line)],
    }


def _is_about(query: str, hit: PassageHit, codes: Sequence[str]) -> bool:
    """A note about one sector only answers a question without a product if the question names that sector, or if one of
    the products that the user may mean belongs to it."""
    chapters = hit.passage.hs
    if "*" in chapters or any(matches_any(code, chapters) for code in codes):
        return True
    return bool(set(tokenize(query)) & set(tokenize(hit.passage.title)) - NOT_A_PRODUCT)


def _source(number: int, hit: PassageHit, library: LibrarySearch | None) -> Source:
    passage = hit.passage
    link = passage.sources[0] if passage.sources else {"url": "", "label": ""}
    url, file_url = library.open_source(link["label"], link["url"]) if library else (link["url"], "")
    return Source(
        number=number,
        passage_id=passage.id,
        title=passage.title,
        heading=passage.heading,
        text=passage.text,
        confidence=passage.confidence,
        url=url,
        publisher=link["label"],
        file_url=file_url,
    )


def _law_source(number: int, hit: LawHit) -> Source:
    return Source(
        number=number,
        passage_id=hit.passage.id,
        title=hit.document.short_title,
        heading=hit.passage.heading,
        text=hit.excerpt,
        confidence="official",
        url=hit.url,
        publisher=hit.document.publisher,
        kind="law",
        place=hit.passage.place,
        file_url=hit.copy_url,
        version=hit.document.note,
    )


async def search_notes(call: dict[str, Any], runtime: Runtime[Context]) -> dict[str, Any]:
    step("search", PARTS["search"], "active")
    found = await runtime.context.services.knowledge.find(
        call["queries"],
        code=call["code"],
        topic=call["topic"],
        limit=24 if call["topic"] else 5,
        laws=MAX_LAWS if call["is_question"] else 0,
    )
    hits, laws = found.notes, [law for law in found.laws if law.is_a_match]
    best = max((hit.relevance for hit in hits if hit.relevance is not None), default=None)
    refuse_below = call["refuse_below"]
    if best is not None and refuse_below is not None and best < max(refuse_below, UNKNOWN) and not laws:
        if best < refuse_below:
            is_unclear = call["is_short"] and not call["is_question"]
            text = ANSWERS["nothing_known"] if is_unclear else REFUSALS["off_topic"]
        else:
            is_unclear, text = True, ANSWERS["not_found"]
        refusal = answer(
            text.to(call["language"]),
            "clarify" if is_unclear else "refused",
            {"language": call["language"], "topics": ["general"]},
            question=ask_product(),
        )
        return {**refusal, "steps": [step("search", FOUND_NOTHING)]}
    if call["topic"] and not call["is_question"]:
        best = None  # "I sell IT services" asks for the whole picture, not for one note
    is_clear = (
        best is not None and best >= CLEAR_ANSWER and _is_about(call["queries"][0], hits[0], call["codes"])
    )
    if best is not None and (call["needs_product"] or (is_clear and len(call["queries"]) == 1)):
        hits = [hit for hit in hits if (hit.relevance or 0) >= 0]  # weaker notes would only distract
    if call["topic"] and is_clear:
        hits = hits[:6]
    if call["needs_product"]:
        hits = [hit for hit in hits if _is_about(call["queries"][0], hit, call["codes"])]
        # Without the product, only a law about all products can be the answer.
        laws = [law for law in laws if law.is_named or call["code"] or "*" in law.passage.hs]
    # A note says it in plain words. The official text itself answers if it is named and no note was written from it, or
    # if no note fits.
    names_law = bool(laws) and laws[0].is_named
    has_note = bool(hits) and (laws[0].is_behind_note if names_law else best is None or best >= 0)
    law_leads = bool(laws) and not is_clear and not has_note
    if law_leads:
        hits = [hit for hit in hits if (hit.relevance or 0) >= 0]
    ordered: list[LawHit | PassageHit] = [*laws, *hits] if law_leads else [*hits, *laws]
    library = runtime.context.services.knowledge.library
    sources = [
        _law_source(number, hit) if isinstance(hit, LawHit) else _source(number, hit, library)
        for number, hit in enumerate(ordered, start=1)
    ]
    line = FOUND_NOTE.fill(title=sources[0].title) if sources else FOUND_NOTHING
    return {
        # "How long must I keep records?" is about origin but needs no product
        "note_is_enough": is_clear or law_leads or names_law,
        # Few translated words score low even when the note is right, so this only counts for English.
        "notes_are_weak": call["language"] == "en" and best is not None and best < 0 and not law_leads,
        "sources": plain(sources),
        "steps": [step("search", line)],
    }


# --- the answer ---------------------------------------------------------------------------------------------------------


def _material(state: State) -> Material:
    question = question_of(state)
    results, remark = results_of(state), state["remark"]
    if remark in {"ask_product", "ask_which", "unknown_code"} and question is None:
        remark = ""  # a note answers it without the product
    if not remark and "plan" in state["topics"]:
        remark = "plan"
    if not remark and (question or state["is_answered"] or not state["question"]):
        remark = "noted"
    return Material(
        question=state["question"],
        language=state["language"],
        results=results,
        sources=sources_of(state),
        history=state.get("history", []),
        case=case_of(state),
        note_is_clear=state["note_is_enough"],
        assumed=state.get("assumed", []),
        failed=state.get("failed", []),
        next_question=question,
        remark=remark,
        problems=state.get("problems", []),
    )


async def write(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    material, writer = _material(state), runtime.context.writer
    # Nothing to explain, or the rule on its own: a model would try to judge the product before the engine can.
    # What the agreement offers a service is a legal text, so its summary is fixed until somebody asks for more.
    fixed = {"origin_rule"}
    if not _is_question(state) or (material.case.service == "other" and not material.note_is_clear):
        fixed.add("service_offer")
    is_fixed = not material.has_content or any(result.tool in fixed for result in material.results)
    if is_fixed or material.language not in writer.languages:
        writer = TemplateWriter()
    is_model = not isinstance(writer, TemplateWriter)
    attempt = state["attempts"] + 1
    if attempt == 1 and state.get("results"):
        say("case", case=state["case"])  # the actions may have added a verdict or an assumption
    steps = [step("write", PARTS["write"], "active")] if is_model else []
    draft = ""
    try:
        async with asyncio.timeout_at(runtime.context.deadline):
            async for piece in writer.write(material):
                draft += piece
                say("token", text=piece)
        if is_model:
            draft = complete_citations(without_closing_question(draft), material.sources)
            if material.note_is_clear or not material.results or material.case.service:
                draft = with_basis(draft, material.sources)
            # Not left to the model, because the user must always hear about a guess.
            if assumed := assumptions(material.case, material.assumed):
                draft += f"\n\n{assumed.to(material.language)}"
    except ModelRefusedError:
        return {
            "draft": "",
            "attempts": MAX_ATTEMPTS,
            "problems": ["The model declined to answer."],
            "steps": steps,
        }
    except AnswerCutOffError:  # what is there may be correct, so the check of the numbers would not notice
        problems = ["The answer was too long, so its end is missing."]
        return {"draft": "", "attempts": attempt, "problems": problems, "steps": steps}
    except Exception as error:  # provider errors: show checked facts instead of an error page
        log.warning("writer_failed", error=f"{type(error).__name__}: {error}"[:300])
        problems = ["The language model is not available."]
        return {"draft": "", "attempts": MAX_ATTEMPTS, "problems": problems, "steps": steps}
    return {"draft": draft.strip(), "attempts": attempt, "problems": [], "steps": steps}


def _numbered(text: str, cited: list[Source]) -> tuple[str, list[Source]]:
    """The user sees only the cited notes, so their numbers start at 1."""
    new = {source.number: number for number, source in enumerate(cited, start=1)}
    text = re.sub(r"\[(\d+)\]", lambda found: f"[{new.get(int(found[1]), int(found[1]))}]", text)
    return text, [source.model_copy(update={"number": new[source.number]}) for source in cited]


async def verify(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Every number and citation in the draft must exist in the evidence. Otherwise repair once, then fall back."""
    material = _material(state)
    is_by_model = any(line["id"] == "write" for line in state["steps"])
    problems = state["problems"] or check_answer(
        state["draft"],
        question=" ".join([state["question"], *(turn["text"] for turn in material.history[-4:])]),
        results=material.results,
        sources=material.sources,
        # Templates are in the right language, but names of EU rules can be longer than the rest.
        language=state["language"] if is_by_model else "en",
        case=case_words(material.case),
        is_origin_open=is_by_model and bool(material.results) and not material.case.verdict,
    )
    checks = [*state["checks"], *problems]
    if problems and state["attempts"] < MAX_ATTEMPTS:
        say("restart")
        return {"problems": problems, "checks": checks}
    question = material.next_question
    outcome = "clarify" if question and not material.has_content else "answered"
    text = state["draft"]
    if problems:
        log.warning("answer_replaced", problems=problems)
        text, outcome = TemplateWriter().compose(material), "fallback"
    elif material.failed and not material.results:
        outcome = "fallback"
    cited = [source for source in material.sources if f"[{source.number}]" in text]
    # The place in the law belongs to an answer from a note, also if the model did not mention it.
    law = next((source for source in material.sources if source.kind == "law"), None)
    if cited and law and law not in cited:
        cited.append(law)
    text, cited = _numbered(text, cited)
    # Without a citation, a note is only worth a look if it fits the question.
    is_far_off = state["notes_are_weak"] and "services" not in state["topics"]
    others = [] if material.results and is_far_off else material.sources[:2]
    return {
        "problems": [],
        "steps": [step("write", CHECKED)] if is_by_model else [],
        **answer(
            text,
            outcome,
            state,
            results=material.results,
            sources=cited or others,
            checks=checks,
            question=question,
        ),
    }


def after_verify(state: State) -> str:
    return "finish" if state.get("answer") else "write"


_ACCOUNT = Suggestion(
    label=Text(en="Create a free account", hi="मुफ़्त खाता बनाएँ", ta="இலவசக் கணக்கை உருவாக்குங்கள்"), link="/sign-in"
)
_OVERVIEW: tuple[Topic, ...] = ("duty", "origin", "requirements", "market")


async def finish(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
    """Adds what every answer has: the case, the work steps, and what to do next if nothing is open."""
    made, case = Answer.model_validate(state["answer"]), case_of(state)
    offers: list[Suggestion] = []
    if made.question is None and made.outcome != "refused":
        before = state.get("last_topics", [])
        if not case.verdict:
            before = without(before, "origin")  # the check was started and not finished
        done: list[Topic] = [*made.topics, *before]
        if "overview" in done:
            done += _OVERVIEW
        if "plan" in made.topics:
            done = without(done, "plan")
        is_new_statement = bool(made.statement_id) and runtime.context.is_guest
        offers = [_ACCOUNT] if is_new_statement else []
        known = {state["question"], *(turn["text"] for turn in state.get("history", []))}
        if _is_question(state):
            known |= {source.passage_id for source in made.sources}
        offers = [*offers, *suggestions(case, done, frozenset(known))][:3]
    names = names_of(case)
    complete = {"case": case, "steps": state.get("steps", []), "suggestions": offers, **names}
    return {"answer": Answer.model_validate(made.model_dump() | complete).model_dump(mode="json")}


# --- the graph ----------------------------------------------------------------------------------------------------------

Graph = CompiledStateGraph[State, Context, State, State]


def _unless_answered(next_node: str) -> Callable[[State], str]:
    return lambda state: "finish" if state.get("answer") else next_node


def build_graph(checkpointer: BaseCheckpointSaver[Any] | None = None) -> Graph:
    graph: StateGraph[State, Context, State, State] = StateGraph(State, context_schema=Context)
    nodes: dict[str, Any] = {
        "guard": guard,
        "understand": understand,
        "update_case": update_case,
        "act": act,
        "search_notes": search_notes,
        "write": write,
        "verify": verify,
        "statement": statement,
        "finish": finish,
    }
    for name, node in nodes.items():
        graph.add_node(name, _timed(name, node))
    graph.add_edge(START, "guard")
    graph.add_conditional_edges("guard", _unless_answered("understand"), ["finish", "understand"])
    graph.add_edge("understand", "update_case")
    graph.add_conditional_edges("update_case", route_work, ["act", "search_notes", "statement", "write"])
    graph.add_edge("act", "write")
    graph.add_conditional_edges("search_notes", _unless_answered("write"), ["write", "finish"])
    graph.add_edge("write", "verify")
    graph.add_conditional_edges("verify", after_verify, ["write", "finish"])
    graph.add_edge("statement", "finish")
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=checkpointer)
