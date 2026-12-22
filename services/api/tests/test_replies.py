"""Short replies to the open question of the last answer, in three languages and in Latin letters."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from niryat_api.assistant.case import CaseFacts, Choice, NextQuestion
from niryat_api.assistant.replies import read_reply
from niryat_api.language import Text

TODAY = date(2026, 12, 22)


def question(id_: str, *choices: tuple[str, CaseFacts]) -> NextQuestion:
    return NextQuestion(
        id=id_,
        text=Text(en="?"),
        choices=[Choice(label=Text(en=words), facts=facts) for words, facts in choices],
    )


GROWN = question(
    "grown",
    ("Yes, in India", CaseFacts(wholly_obtained=True)),
    ("No, it is imported", CaseFacts(wholly_obtained=False)),
    ("I am not sure", CaseFacts(unsure=["grown"])),
)


@pytest.mark.parametrize("words", ["yes", "Yes, in India", "haan ji", "जी हाँ", "ஆமாங்க", "aama", "Yes please"])
def test_yes(words: str) -> None:
    reply = read_reply(words, GROWN, TODAY)
    assert reply and reply.is_complete and reply.facts.wholly_obtained is True


@pytest.mark.parametrize("words", ["no", "nahi", "नहीं", "illai", "இல்லை", "it is imported"])
def test_no(words: str) -> None:
    reply = read_reply(words, GROWN, TODAY)
    assert reply and reply.facts.wholly_obtained is False


@pytest.mark.parametrize(
    "words", ["I don't know", "not sure", "pata nahi", "पता नहीं", "theriyaathu", "தெரியாது"]
)
def test_not_sure_is_not_a_no(words: str) -> None:
    reply = read_reply(words, GROWN, TODAY)
    assert reply and reply.facts.unsure == ["grown"] and reply.facts.wholly_obtained is None


def test_more_words_after_a_yes_are_read_as_well() -> None:
    reply = read_reply("Yes, and the buyer is in Italy and takes 200 kg per month", GROWN, TODAY)
    assert reply and not reply.is_complete and reply.facts.wholly_obtained is True


def test_a_question_is_not_an_answer() -> None:
    assert read_reply("What does grown mean?", GROWN, TODAY) is None


def test_stopping_adds_nothing() -> None:
    reply = read_reply("not now", GROWN, TODAY)
    assert reply and reply.remark == "stopped" and reply.facts == CaseFacts()


@pytest.mark.parametrize(
    ("asked", "words", "expected"),
    [
        ("invoice_number", "it is INV-2045/26", {"invoice_number": "INV-2045/26"}),
        ("invoice_date", "today", {"invoice_date": TODAY}),
        ("invoice_date", "1 July 2027", {"invoice_date": date(2027, 7, 1)}),
        ("place", "in Tiruppur", {"place": "Tiruppur"}),
        ("business_name", "We are Lotus Knits", {"business_name": "Lotus Knits"}),
    ],
)
def test_details_of_the_statement(asked: str, words: str, expected: dict[str, Any]) -> None:
    reply = read_reply(words, question(asked), TODAY)
    assert reply and reply.facts == CaseFacts(**expected)


def test_who_does_not_know_the_invoice_number_hears_where_it_is() -> None:
    reply = read_reply("I don't know", question("invoice_number"), TODAY)
    assert reply and reply.remark == "look_it_up"
