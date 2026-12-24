"""People who sell a service instead of goods. There is no duty on it, so the answer comes from other parts of the deal."""

from __future__ import annotations

from datetime import date

import pytest
from niryat_api.assistant.case import Case, CaseFacts, merge
from niryat_api.assistant.schemas import Source
from niryat_api.assistant.service_offer import service_offer
from niryat_api.assistant.understanding.facts import Reader
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.topics import speaks_of_trade, wants_to_import
from niryat_api.assistant.writer import with_basis
from test_conversation import Chat, chat
from tradecore.knowledge import load_passages

__all__ = ["chat"]  # the fixture
TODAY = date(2026, 12, 23)


@pytest.mark.parametrize(
    ("words", "kind"),
    [
        ("I want to sell IT services", "it"),
        ("i want to sell it services", "it"),
        ("software development for clients in Germany", "it"),
        ("Can I send my software developers to a client in Germany?", "it"),
        ("We make mobile apps", "it"),
        ("software", "it"),
        ("I am an architect and want clients in Italy", "other"),
        ("I run a call centre", "other"),
        ("I want to sell my service in Europe", "other"),
        ("I offer yoga classes online", "other"),
        # goods, and words that only sound like a service
        ("I sell it to Germany", ""),
        ("I SELL IT TO GERMANY", ""),
        ("We are engineers and sell pumps", ""),
        ("I make cotton bags", ""),
        ("Does it support small firms?", ""),
        ("Which software do I need for the statement?", ""),
        ("Does ECGC provide services for exporters?", ""),
        ("How do I use this app for my company?", ""),
        ("Do I need a consultant?", ""),
    ],
)
def test_a_service_is_recognised_by_the_words(words: str, kind: str) -> None:
    assert Reader(words, Case(), TODAY).facts().service == kind


def test_goods_and_services_replace_each_other() -> None:
    shirts = merge(Case(), CaseFacts(product="cotton t-shirt", hs_code="610910", destination="DE"), "said")
    software = merge(shirts, CaseFacts(service="it"), "said")
    assert (software.service, software.product, software.hs_code) == ("it", "", "")
    assert software.destination == "DE"
    assert merge(software, CaseFacts(destination="FR"), "said").service == "it"
    assert merge(software, CaseFacts(product="leather bags"), "said").service == ""


@pytest.mark.parametrize(
    ("country", "words"),
    [
        ("DE", "The list names no extra limit"),
        ("AT", "may first test if its own market needs the service"),
        ("DK", "For more than three months"),
        ("FI", "special knowledge"),
    ],
)
def test_the_limits_for_it_staff_are_those_of_the_agreement(country: str, words: str) -> None:
    """Appendix 8-A-2, computer and related services."""
    facts = service_offer("it", country, date(2027, 6, 1)).facts
    assert words in next(fact.value for fact in facts if fact.label.startswith("IT staff in"))


def test_every_sentence_is_proved_by_a_note() -> None:
    notes = {passage.id: passage for passage in load_passages()}
    for kind in ("it", "other"):
        based_on = service_offer(kind, "", date(2027, 6, 1)).data["based_on"]
        assert all("services" in notes[id_].topics for id_ in based_on)


async def test_it_services_get_an_answer_with_sources(chat: Chat) -> None:
    answer = await chat.say("I want to sell IT services")
    assert answer["outcome"] == "answered"
    assert answer["topics"] == ["services"]
    assert answer["text"].startswith("Yes, the agreement also covers IT services.")
    assert "customs duty" in answer["text"]
    assert [result["tool"] for result in answer["results"]] == ["service_offer"]
    assert {source["passage_id"] for source in answer["sources"]} == {
        "services#1",
        "services#3",
        "staff-in-the-eu#1",
    }
    assert all(f"[{source['number']}]" in answer["text"] for source in answer["sources"])
    assert answer["question"] is None

    # A question about duty has no other answer now, and nobody asks for a product.
    duty = await chat.say("How much duty does my client in Austria pay?")
    assert duty["topics"] == ["services"]
    assert duty["question"] is None
    assert any("Austria" in fact["label"] for fact in duty["results"][0]["facts"])

    offered = answer["suggestions"][0]
    staff = await chat.say(offered["label"]["en"], topic=offered["topic"])
    assert "12 months" in staff["text"]
    assert offered["label"]["en"] not in [s["label"]["en"] for s in staff["suggestions"]]

    goods = await chat.say("I also sell cotton t-shirts")
    assert goods["product_code"] == "610910"
    assert goods["case"]["service"] == ""


async def test_words_that_fit_several_products_say_so(chat: Chat) -> None:
    several = await chat.say("I sell shoes")
    assert several["question"]["choices"]
    assert several["text"].startswith("I found more than one kind")


@pytest.mark.parametrize(
    "words", ["How do I get paid safely?", "I want to import wine from Italy", "How do I find buyers?"]
)
def test_questions_of_beginners_are_about_trade(words: str) -> None:
    assert speaks_of_trade(Message(words))


async def test_imports_get_the_note_about_the_other_direction(chat: Chat) -> None:
    answer = await chat.say("I want to import wine from Italy")
    assert answer["outcome"] == "answered"
    assert answer["sources"][0]["passage_id"].startswith("importing-from-the-eu#")
    assert not wants_to_import(Message("I want to import yarn from China"))


def test_an_answer_without_a_citation_gets_the_note_it_is_made_of() -> None:
    words = "Keep the records for five years."
    note = Source(
        number=3,
        passage_id="x#1",
        title="",
        heading="",
        text=words,
        confidence="official",
        url="",
        publisher="",
    )
    assert with_basis("Keep your records for five years.", [note]) == "Keep your records for five years. [3]"
    assert with_basis("Bananas are yellow and sweet.", [note]) == "Bananas are yellow and sweet."


def test_the_weather_is_not_about_trade() -> None:
    assert not speaks_of_trade(Message("What is the weather in Berlin?"))
