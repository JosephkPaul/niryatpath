"""Decides what a message says and what it needs: with a language model, or with rules when there is none."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date
from typing import Protocol, cast

import structlog
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from niryat_api.assistant.case import Case, CaseFacts, Material, Topic
from niryat_api.assistant.prompts import PLANNER, planner_message
from niryat_api.assistant.schemas import Plan, Reading, Turn
from niryat_api.assistant.understanding import amounts
from niryat_api.assistant.understanding.facts import Reader
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.places import EU_CODES, INDIA
from niryat_api.assistant.understanding.sourcing import english_material, origin_of
from niryat_api.assistant.understanding.topics import speaks_of_trade, topics_of, wants_to_import
from niryat_api.search.text import english_keywords, tokenize

log = structlog.get_logger()


#: Without these words, the note about the other direction does not fit much better than those about exports.
_IMPORTS = "What happens to India's duty on these EU goods?"


class Planner(Protocol):
    async def plan(self, question: str, history: Sequence[Turn], case: Case) -> Plan: ...


class RulePlanner:
    """Word lists and patterns. Not clever, but instant, free and predictable."""

    async def plan(self, question: str, history: Sequence[Turn], case: Case) -> Plan:
        reader = Reader(question, case, date.today())
        if not case.hs_code and wants_to_import(reader.message):
            return Plan(topics=["general"], facts=CaseFacts(), searches=[f"{question}: {_IMPORTS}"])
        facts = reader.facts()
        return Plan(
            topics=topics_of(reader.message, facts), facts=facts, searches=[english_keywords(question)]
        )


class ModelPlanner:
    """The model reads the meaning, the rules read amounts, codes, dates and places.

    Both have a job that suits them: a model understands "my buyer wants a lower price" and words that no list knows, and
    code never misreads a number. The rules are also the referee: what decides money or origin only counts if the words
    of the message support it. If the model fails or needs too long, the rules alone are still a usable plan.
    """

    def __init__(self, model: BaseChatModel, rules: Planner, limit_s: float | None = None) -> None:
        self._model = model.with_structured_output(Reading, method="json_schema")
        self._rules = rules
        self._limit_s = limit_s

    async def plan(self, question: str, history: Sequence[Turn], case: Case) -> Plan:
        plan = await self._rules.plan(question, history, case)
        message = Message(question)
        if not case.hs_code and wants_to_import(message):
            return plan
        messages = [SystemMessage(PLANNER), HumanMessage(planner_message(question, history, case))]
        try:
            async with asyncio.timeout(self._limit_s):
                reading = cast(Reading | None, await self._model.ainvoke(messages))
        except Exception as error:  # a planner that fails must not stop the answer
            log.warning("planner_failed", error=f"{type(error).__name__}: {error}"[:300])
            return plan
        if reading is None:
            return plan
        if reading.off_topic and not (speaks_of_trade(message) or _has_facts(plan)):
            return Plan(topics=["general"], facts=CaseFacts(), searches=plan.searches, off_topic=True)
        # The plain question finds notes best. Only a Hindi or Tamil question needs the English words of the model first.
        found, own = [query.strip() for query in reading.searches if query.strip()], plan.searches
        searches = [*own, *found] if question.isascii() else [*found, *own]
        facts = _facts(message, plan.facts, reading)
        if plan.facts.service or ("services" in reading.topics and not plan.facts.product):
            service = {"service": plan.facts.service or "other", "product": ""}
            facts = facts.model_copy(update=service)
        elif case.service and set(tokenize(facts.product)).isdisjoint(tokenize(question)):
            facts = facts.model_copy(update={"product": ""})  # the model took "IT services" from the case
        return Plan(
            topics=["services"] if facts.service else _topics(reading.topics, plan.topics, facts, case),
            facts=facts,
            searches=list(dict.fromkeys(searches))[:3],
            off_topic=False,
        )


def _has_facts(plan: Plan) -> bool:
    """The rules find "cricket" in the list of products, so a product alone does not make a question about trade."""
    facts = plan.facts.model_dump(exclude_defaults=True, exclude={"product"})
    return bool(facts) or not set(plan.topics) <= {"general", "overview"}


def _topics(
    from_model: Sequence[Topic], from_rules: Sequence[Topic], facts: CaseFacts, case: Case
) -> list[Topic]:
    """A document is only prepared when the rules see a clear request for it, because the model may be tricked."""
    if "statement" in from_rules:
        return ["statement"]
    general: list[Topic] = ["general"]
    ignored: set[Topic] = {"general", "statement", "services"}
    if not (facts.product or facts.hs_code or case.hs_code):
        # "How do I find buyers?" and "How do I start?" are no questions for the list of products or an export plan.
        unnamed: set[Topic] = {"market", "plan"}
        ignored |= unnamed.difference(from_rules)
    wanted = dict.fromkeys([*from_model, *from_rules])
    topics: list[Topic] = [topic for topic in wanted if topic not in ignored]
    return topics or general


def _materials(message: Message, by_rules: list[Material], reading: Reading) -> list[Material]:
    """What only the model saw. A country counts if the message names it, otherwise it stays open and is asked."""
    seen = {word for material in by_rules for word in tokenize(material.name)}
    named = {place.entry for place in message.countries}
    materials = list(by_rules)
    for material in reading.materials:
        name, country = english_material(material.name)[:200], material.country.strip().upper()
        words = set(tokenize(name))
        if not words or words & seen or words <= set(tokenize(reading.product)):
            continue
        origin = origin_of(country) if country in named else "unknown"
        materials.append(
            Material(name=name, origin=origin, country=country if origin in ("eu", "other") else "")
        )
    return materials


def _product(rules: CaseFacts, reading: Reading) -> str:
    """The model names rare products and corrects spelling. It is wrong if it names a material or something else."""
    product = reading.product.strip()[:200]
    words = set(tokenize(product))
    materials = {word for material in rules.materials for word in tokenize(material.name)}
    disagrees = bool(rules.product) and words.isdisjoint(tokenize(rules.product))
    return "" if disagrees or words <= materials else product


def _facts(message: Message, rules: CaseFacts, reading: Reading) -> CaseFacts:
    """The facts of the rules, completed with what only the model understood and the words support."""
    update: dict[str, object] = {"materials": _materials(message, rules.materials, reading)}
    if product := _product(rules, reading):
        update["product"] = product
    if not rules.destination and (country := reading.buyer_country.strip().upper()) in EU_CODES:
        update["destination"] = country
    if rules.value_eur is None:
        update["value_eur"] = amounts.is_amount_in(message, reading.amount, reading.currency or "EUR")
    if rules.net_weight_kg is None:
        update["net_weight_kg"] = amounts.is_weight_in(message, reading.weight_kg)
    names_india = any(place.entry == INDIA for place in message.countries)
    if rules.all_indian is None and reading.all_indian and names_india and not update["materials"]:
        update["all_indian"] = True
    return rules.model_copy(update=update)
