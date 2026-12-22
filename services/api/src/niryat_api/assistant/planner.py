"""Decides what a question needs: with a language model, or with simple rules when there is none."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from datetime import date
from typing import Protocol, cast

import structlog
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from niryat_api.assistant.prompts import PLANNER, planner_message
from niryat_api.assistant.schemas import Plan, Reading, StatementDetails, Topic, Turn
from niryat_api.search.text import english_keywords, tokenize

log = structlog.get_logger()


class Planner(Protocol):
    async def plan(self, question: str, history: Sequence[Turn], known_product: str) -> Plan: ...


_TOPIC_WORDS: dict[Topic, frozenset[str]] = {
    "duty": frozenset("duty tariff rate percent save saving cheaper gsp mfn zero customs free much".split()),
    "origin": frozenset(
        "origin originate qualify qualifie material yarn fabric component input imported chinese"
        " china vietnam bangladesh made foreign bom raw".split()
    ),
    "requirements": frozenset(
        "certificate certification ce reach label labelling packaging compliance comply standard"
        " test testing safety eudr cbam carbon deforestation chemical azo pesticide residue hygiene"
        " requirement regulation law geolocation passport marking".split()
    ),
    "market": frozenset(
        "market demand competitor rival opportunity growth share competition popular best".split()
    ),
}
_STATEMENT = re.compile(
    r"\b(draft|prepare|create|make|write|generate|issue|fill)\b.{0,40}\b(statement|declaration)\b|(स्टेटमेंट|घोषणा).{0,20}(बना|तैयार)",
    re.IGNORECASE,
)
_HS_CODE = re.compile(r"(?<![\d.,-])(\d{4}[ .]?\d{2}(?:[ .]?\d{2})?)(?![\d-])")
_EURO = re.compile(
    r"(?:€|eur(?:o|os)?)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:€|eur(?:o|os)?\b)", re.IGNORECASE
)
_WEIGHT = re.compile(r"([\d,]+(?:\.\d+)?)\s*(kg|kilos?|tonnes?|tons?)\b", re.IGNORECASE)
_INVOICE = re.compile(r"\binvoice\s*(?:no\.?|number|#)?\s*[:#]?\s*([A-Z0-9][\w/-]*\d[\w/-]*)", re.IGNORECASE)
_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_PLACE = re.compile(r"\b(?:signed (?:in|at)|place(?: is)?:?)\s+([A-Z][a-z]+(?: [A-Z][a-z]+)?)")


def _amount(text: str) -> float:
    return float(text.replace(",", ""))


def _statement_details(question: str) -> StatementDetails:
    invoice, day, place = _INVOICE.search(question), _DATE.search(question), _PLACE.search(question)
    try:
        invoice_date = date(*map(int, day.groups())) if day else None
    except ValueError:
        invoice_date = None
    return StatementDetails(
        invoice_number=invoice[1] if invoice else "",
        invoice_date=invoice_date,
        place=place[1] if place else "",
    )


class RulePlanner:
    """Keywords and patterns. Not clever, but instant, free and predictable."""

    async def plan(self, question: str, history: Sequence[Turn], known_product: str) -> Plan:
        words = set(tokenize(question))
        topics: list[Topic] = [topic for topic, triggers in _TOPIC_WORDS.items() if words & triggers]
        if _STATEMENT.search(question):
            topics = ["statement"]
        code, euro, weight = _HS_CODE.search(question), _EURO.search(question), _WEIGHT.search(question)
        kilos = _amount(weight[1]) * (1000 if weight[2].lower().startswith("t") else 1) if weight else None
        return Plan(
            topics=topics or ["general"],
            hs_code=re.sub(r"\D", "", code[1]) if code else "",
            shipment_value_eur=_amount(euro[1] or euro[2]) if euro else None,
            net_weight_kg=kilos,
            searches=[english_keywords(question)],
            statement=_statement_details(question),
        )


class ModelPlanner:
    """The model reads the meaning, the rules read codes, amounts and dates.

    Both have a job that suits them: a model understands "my buyer wants a lower price", and a regular expression
    never misreads a number. If the model fails or needs too long, the rules alone are still a usable plan.
    """

    def __init__(self, model: BaseChatModel, rules: Planner, limit_s: float | None = None) -> None:
        self._model = model.with_structured_output(Reading, method="json_schema")
        self._rules = rules
        self._limit_s = limit_s

    async def plan(self, question: str, history: Sequence[Turn], known_product: str) -> Plan:
        plan = await self._rules.plan(question, history, known_product)
        messages = [SystemMessage(PLANNER), HumanMessage(planner_message(question, history, known_product))]
        try:
            async with asyncio.timeout(self._limit_s):
                reading = cast(Reading | None, await self._model.ainvoke(messages))
        except Exception as error:  # a planner that fails must not stop the answer
            log.warning("planner_failed", error=f"{type(error).__name__}: {error}"[:300])
            return plan
        if reading is None:
            return plan
        # The plain question finds notes best. Only a Hindi question needs the English words of the model first.
        found, own = [query.strip() for query in reading.searches if query.strip()], plan.searches
        searches = [*own, *found] if question.isascii() else [*found, *own]
        return plan.model_copy(
            update={
                "topics": _merge(reading.topics, plan.topics),
                "product": reading.product.strip(),
                "searches": list(dict.fromkeys(searches))[:3],
                "off_topic": reading.off_topic and plan.topics == ["general"],
            }
        )


def _merge(from_model: Sequence[Topic], from_rules: Sequence[Topic]) -> list[Topic]:
    """A document is only prepared when the rules see a clear request for it, because the model may be tricked."""
    if "statement" in from_rules:
        return ["statement"]
    general: list[Topic] = ["general"]
    wanted = dict.fromkeys([*from_model, *from_rules])
    topics: list[Topic] = [topic for topic in wanted if topic not in ("general", "statement")]
    return topics or general
