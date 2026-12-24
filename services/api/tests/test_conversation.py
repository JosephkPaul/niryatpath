"""A conversation as a new user has it: a few words, a few taps, and an answer with everything after each of them."""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from niryat_api.errors import AppError
from niryat_api.services import Services
from test_assistant import ask, events


class Chat:
    """One conversation in the browser of a guest."""

    def __init__(self, browser: httpx.AsyncClient, language: str = "en") -> None:
        self._browser = browser
        self.language = language
        self.last: dict[str, Any] = {}

    async def say(self, words: str = "", **more: Any) -> dict[str, Any]:
        body = {"language": self.language, "conversation_id": self.last.get("conversation_id"), **more}
        self.last = await ask(self._browser, words, **body)
        return self.last

    async def tap(self, label: str) -> dict[str, Any]:
        choices = self.last["question"]["choices"]
        facts = next(choice["facts"] for choice in choices if choice["label"][self.language] == label)
        return await self.say(facts=facts)

    async def messages(self) -> list[dict[str, Any]]:
        url = f"/api/v1/assistant/conversations/{self.last['conversation_id']}"
        history: list[dict[str, Any]] = (await self._browser.get(url)).json()
        return history

    async def decide(self, approved: bool) -> dict[str, Any]:
        url = f"/api/v1/assistant/conversations/{self.last['conversation_id']}/decision"
        self.last = events(await self._browser.post(url, json={"approved": approved}))[-1][1]
        return self.last

    @property
    def tools(self) -> list[str]:
        return [result["tool"] for result in self.last["results"]]

    @property
    def asked(self) -> str:
        return str(self.last["question"]["id"]) if self.last["question"] else ""


@pytest.fixture
async def chat(client: httpx.AsyncClient) -> Chat:
    assert (await client.post("/api/v1/auth/guest?locale=en")).is_success
    return Chat(client)


async def test_a_few_words_bring_the_whole_picture(chat: Chat) -> None:
    started = time.perf_counter()
    answer = await chat.say("cotton t-shirts to Hamburg, 50000 euro")
    assert time.perf_counter() - started < 1
    assert chat.tools == ["duty_savings", "eu_requirements", "market_position"]
    assert "EUR 4,800" in answer["text"] and len(answer["text"]) < 450
    assert chat.asked == "steps" and answer["suggestions"] == []  # one thing at a time
    assert answer["case"]["destination"] == "DE" and answer["case"]["known_from"]["value_eur"] == "said"
    lines = {step["id"]: step["text"]["en"] for step in answer["steps"]}
    assert lines["market"].startswith("EU market: EUR") and "HS 6109 10" in lines["product"]


async def test_a_tap_continues_and_the_case_stays(chat: Chat) -> None:
    await chat.say("cotton t-shirts to Hamburg, 50000 euro")
    answer = await chat.tap("Knitting, cutting and sewing")
    assert answer["case"]["verdict"] == "QUALIFIES"
    assert answer["case"]["value_eur"] == 50000 and answer["case"]["known_from"]["operations"] == "tapped"
    assert chat.tools == ["check_origin"] and "counts as Indian" in answer["text"]
    assert [offer["topic"] for offer in answer["suggestions"]] == ["statement", "cost", "plan"]
    assert (await chat.messages())[-2]["text"] == "Knitting, cutting and sewing"  # the words on the button


async def test_a_suggestion_can_be_tapped(chat: Chat) -> None:
    await chat.say("turmeric")
    await chat.say("yes")
    label = next(o["label"]["en"] for o in chat.last["suggestions"] if o["topic"] == "statement")
    answer = await chat.say(topic="statement")
    assert answer["topics"] == ["statement"] and chat.asked == "invoice_number"
    assert (await chat.messages())[-2]["text"] == label


async def test_words_that_fit_several_products_become_a_question(chat: Chat) -> None:
    answer = await chat.say("bags")
    assert answer["outcome"] == "clarify" and chat.asked == "product"
    assert len(answer["question"]["choices"]) == 4 and answer["results"] == []
    await chat.say("leather")  # the words are clear enough, no tap needed
    assert chat.last["product_code"] == "420221" and "duty_savings" in chat.tools


@pytest.mark.parametrize(
    ("language", "yes", "unsure"),
    [
        ("en", "yes", "I don't know"),
        ("en", "haan", "pata nahi"),
        ("hi", "हाँ", "पता नहीं"),
        ("ta", "ஆமா", "தெரியாது"),
        ("ta", "aam", "theriyaathu"),
    ],
)
async def test_short_replies_answer_the_open_question(
    chat: Chat, language: str, yes: str, unsure: str
) -> None:
    chat.language = language
    await chat.say("turmeric")
    assert chat.asked == "grown"
    assert (await chat.say(yes))["case"]["verdict"] == "QUALIFIES"
    chat.last = {}
    await chat.say("turmeric")
    assert "grown" in (await chat.say(unsure))["case"]["unsure"]


async def test_no_is_an_answer_too(chat: Chat) -> None:
    await chat.say("turmeric")
    assert (await chat.say("nahi"))["case"]["wholly_obtained"] is False


async def test_unclear_words_leave_the_question_open(chat: Chat) -> None:
    await chat.say("turmeric")
    answer = await chat.say("okay")
    assert answer["outcome"] == "clarify" and chat.asked == "grown"


async def test_a_new_product_starts_a_new_case(chat: Chat) -> None:
    await chat.say("cotton t-shirts to Hamburg, 50000 euro")
    await chat.tap("Knitting, cutting and sewing")
    answer = await chat.say("And turmeric?")
    assert answer["product_code"] == "091030"
    assert answer["case"]["operations"] is None and answer["case"]["verdict"] == ""


async def test_the_page_only_counts_when_the_user_comes_to_it(chat: Chat) -> None:
    await chat.say("What duty applies?", product_code="420221")
    await chat.say("And turmeric?", product_code="420221")
    assert (await chat.say("Which rules apply?", product_code="420221"))["product_code"] == "091030"
    assert (await chat.say("Which rules apply?", product_code="610910"))["product_code"] == "610910"


async def test_an_unknown_code_is_asked_again(chat: Chat) -> None:
    answer = await chat.say("duty on HS 999999?")
    assert answer["outcome"] == "clarify" and chat.asked == "product"
    assert answer["case"]["hs_code"] == ""


async def test_a_document_counts_as_shown(chat: Chat) -> None:
    facts = {"hs_code": "610910", "value_eur": 20000, "destination": "DE"}
    answer = await chat.say(facts=facts, document="invoice.pdf")
    assert answer["case"]["known_from"]["value_eur"] == "shown" and "duty_savings" in chat.tools
    message = (await chat.messages())[0]
    assert message["document"] == "invoice.pdf" and message["details"] is None


async def test_a_dictated_question_is_marked(chat: Chat) -> None:
    await chat.say("turmeric", spoken=True)
    assert [message["spoken"] for message in await chat.messages()] == [True, False]


async def test_an_empty_message_is_refused(chat: Chat, client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/v1/assistant/ask", json={"question": " "})).status_code == 422


@pytest.mark.parametrize(
    ("app_language", "words", "answered_in"),
    [
        ("en", "மஞ்சளுக்கு வரி எவ்வளவு?", "ta"),
        ("ta", "turmeric", "ta"),
        ("hi", "What is the duty on turmeric?", "en"),
    ],
)
async def test_the_script_of_the_words_wins_over_the_app(
    chat: Chat, app_language: str, words: str, answered_in: str
) -> None:
    chat.language = app_language
    assert (await chat.say(words))["language"] == answered_in


async def test_when_the_engine_is_down_the_rest_still_comes(
    chat: Chat, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: Any, **__: Any) -> Any:
        raise AppError("The rules engine does not answer.")

    for name in ("rules", "evaluate"):
        monkeypatch.setattr(services.engine, name, down)
    answer = await chat.say("cotton t-shirts to Hamburg, 50000 euro")
    assert chat.tools == ["duty_savings", "eu_requirements", "market_position"]
    assert [step["state"] for step in answer["steps"] if step["id"] == "origin"] == ["failed"]
    assert "origin" in answer["text"].lower()


async def test_an_assumed_value_is_named_once(chat: Chat) -> None:
    first = await chat.say("How much duty on cotton t-shirts?")
    assert "I assumed" in first["text"] and first["case"]["known_from"]["value_eur"] == "assumed"
    second = await chat.say("60000 euro")
    assert "I assumed" not in second["text"] and "EUR 60,000" in second["text"]


async def test_the_total_cost_uses_an_assumed_weight(chat: Chat) -> None:
    await chat.say("cotton t-shirts to Hamburg, 50000 euro")
    answer = await chat.say("What does my buyer pay in total?")
    assert chat.tools == ["landed_cost"] and "EUR 4,800 less" in answer["text"]
    assert answer["question"] is None


# --- the Statement on Origin ----------------------------------------------------------------------------------------


async def _saved(browser: httpx.AsyncClient, what: str) -> list[dict[str, Any]]:
    """Products or statements. A guest who saved nothing has no business yet."""
    found = (await browser.get(f"/api/v1/my/{what}")).json()
    return found if isinstance(found, list) else []


async def _until_the_draft(chat: Chat) -> dict[str, Any]:
    await chat.say("turmeric to Italy")
    await chat.say("yes")
    await chat.say("Prepare the statement on origin")
    for wanted, reply in (
        ("invoice_number", "it is TC/45"),
        ("invoice_date", "today"),
        ("place", "in Erode"),
        ("business_name", "Kaveri Spices"),
    ):
        assert chat.asked == wanted
        await chat.say(reply)
    return chat.last


async def test_a_guest_gets_a_statement_detail_by_detail(chat: Chat, client: httpx.AsyncClient) -> None:
    draft = await _until_the_draft(chat)
    assert draft["kind"] == "statement"
    assert draft["content"]["exporter_name"] == "Kaveri Spices"
    assert draft["content"]["document"].startswith("Invoice TC/45 of ")
    assert await _saved(client, "products") == []  # nothing before the approval

    done = await chat.decide(approved=True)
    assert done["statement_id"] and done["suggestions"][0]["link"] == "/sign-in"
    assert [product["code"][:6] for product in await _saved(client, "products")] == ["091030"]
    assert done["case"]["invoice_number"] == ""  # the next shipment has another invoice
    assert done["case"]["business_name"] == "Kaveri Spices"


async def test_an_invoice_number_like_a_phone_number_reaches_only_the_document(
    chat: Chat, app: FastAPI
) -> None:
    """The words lose it before anything is stored or traced, and the document still gets it."""
    await chat.say("turmeric to Italy")
    await chat.say("yes")
    await chat.say("Prepare the statement on origin")
    assert chat.asked == "invoice_number"
    answer = await chat.say("it is 9876543210")
    assert answer["case"]["invoice_number"] == "9876543210" and chat.asked == "invoice_date"
    assert (await chat.messages())[-2]["text"] == "it is [PHONE]"
    thread = {"configurable": {"thread_id": answer["conversation_id"]}}
    state = await app.state.assistant._graph.aget_state(thread)
    assert state.values["question"] == "it is [PHONE]" and state.values["removed"] == ["PHONE"]


async def test_a_rejected_draft_leaves_nothing_behind(chat: Chat, client: httpx.AsyncClient) -> None:
    await _until_the_draft(chat)
    await chat.decide(approved=False)
    assert await _saved(client, "products") == []
    assert await _saved(client, "statements") == []


async def test_a_statement_can_be_stopped_and_is_not_made_on_guesses(chat: Chat) -> None:
    await chat.say("Prepare a statement on origin")
    assert chat.asked == "product"
    await chat.say("turmeric")
    assert chat.asked == "grown" and chat.last["topics"] == ["statement"]
    await chat.say("I don't know")
    assert chat.last["case"]["verdict"] != "QUALIFIES" and "kind" not in chat.last
    await chat.say("turmeric")
    await chat.say("yes")
    await chat.say("Prepare the statement on origin")
    stopped = await chat.say("not now")
    assert stopped["outcome"] == "answered" and stopped["question"] is None
