"""The origin check asks only what matters, and never promises more than the facts allow."""

from __future__ import annotations

import re
from datetime import date

import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from journeys import PRODUCTS, SAID, STARTS, Step, answers, start, walk
from niryat_api.assistant.case import Case, CaseFacts, Material, NextQuestion, merge
from niryat_api.assistant.interview import (
    ask_product,
    ask_statement_details,
    examine_origin,
    production,
    suggestions,
    with_assumptions,
)
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.services import Services


async def _examine(services: Services, case: Case) -> Step:
    return Step(case, (), await examine_origin(services, Toolbox(services), case))


async def _talk(services: Services, case: Case, *taps: str) -> Step:
    """Taps one answer after the other."""
    step = await _examine(services, case)
    for tap in taps:
        options = dict(answers(step.finding))
        assert tap in options, f"{tap!r} is not among {list(options)}"
        step = await _examine(services, options[tap])
    return step


# --- journeys -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said", SAID)
async def test_one_sentence_can_be_enough(services: Services, said: str) -> None:
    product, facts, verdict = SAID[said]
    finding = (await _examine(services, start(product, facts))).finding
    assert finding.question is None
    assert finding.result is not None
    assert finding.result.data["verdict"] == verdict
    assert finding.case is not None
    assert finding.case.verdict == verdict


MADE_HERE = "Yes, and we make the product here"
JOURNEYS = [
    ("T-shirts", ["Knitting, cutting and sewing"], "QUALIFIES"),
    ("T-shirts", ["Everything from the yarn on"], "QUALIFIES"),
    ("T-shirts", ["Only cutting and sewing", "From India"], "QUALIFIES"),
    ("T-shirts", ["Only cutting and sewing", "From China or another country"], "DOES_NOT_QUALIFY"),
    ("T-shirts", ["Only cutting and sewing", "I am not sure"], "NEEDS_REVIEW"),
    ("leather bags", ["No, everything is Indian"], "QUALIFIES"),
    ("leather bags", [MADE_HERE, "At most 50 %"], "QUALIFIES"),
    ("leather bags", [MADE_HERE, "More than 50 %", "zip"], "QUALIFIES"),
    ("leather bags", ["We only pack or label imported goods"], "DOES_NOT_QUALIFY"),
    ("shrimp", ["Yes, in India"], "QUALIFIES"),
    ("shrimp", ["No, it is imported"], "DOES_NOT_QUALIFY"),
    ("shrimp", ["I am not sure"], "NEEDS_REVIEW"),
    ("turmeric", ["Yes, in India"], "QUALIFIES"),
    ("steel bottles", ["No, everything is Indian"], "QUALIFIES"),
    ("steel bottles", [MADE_HERE, "I am not sure", "At most 10 %"], "QUALIFIES"),
    ("steel bottles", [MADE_HERE, "I am not sure", "More than 10 %"], "NEEDS_REVIEW"),
    ("gold jewellery", [MADE_HERE, "zip"], "QUALIFIES"),
    ("car parts", [MADE_HERE, "At most 50 %"], "QUALIFIES"),
    ("medicines", [MADE_HERE, "At most 60 %"], "QUALIFIES"),
    ("tiles", ["No, everything is Indian"], "QUALIFIES"),
    ("basmati rice", ["Yes, in India"], "QUALIFIES"),
    ("prepared shrimp", ["Yes, in India", "No, everything is Indian"], "QUALIFIES"),
]


@pytest.mark.parametrize(("product", "taps", "verdict"), JOURNEYS)
async def test_a_few_taps_lead_to_a_verdict(
    services: Services, product: str, taps: list[str], verdict: str
) -> None:
    finding = (await _talk(services, start(product, CaseFacts()), *taps)).finding
    assert finding.result is not None
    assert finding.result.data["verdict"] == verdict


async def test_the_criterion_tells_grown_from_made(services: Services) -> None:
    rice = (await _talk(services, start("basmati rice", CaseFacts()), "Yes, in India")).finding.case
    bags = (
        await _talk(services, start("leather bags", CaseFacts()), "No, everything is Indian")
    ).finding.case
    assert rice is not None
    assert bags is not None
    assert (rice.criterion, bags.criterion) == ("WO", "PSR")


# --- promises that hold for every conversation --------------------------------------------------------------------------

_ANY_CASE = hypothesis_settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
_PRODUCT, _START = st.sampled_from(sorted(PRODUCTS)), st.sampled_from(sorted(STARTS))


async def _assert_backed(services: Services, case: Case) -> None:
    """The request behind a yes passes on the engine, and contains nothing favourable that nobody said."""
    request = production(case)
    assert request is not None
    answer = await services.engine.evaluate(request.model_dump(mode="json", exclude_none=True))
    assert answer["verdict"] == "QUALIFIES"
    origins = {m.name: m.origin for m in case.materials}
    for material in request.materials:
        if material.origin == "WHOLLY_OBTAINED":
            assert case.wholly_obtained is True
        elif material.origin == "ORIGINATING":
            assert case.all_indian or case.wholly_obtained or origins[material.name] in ("india", "eu")
        assert not material.proof_of_origin
    foreign = [m for m in request.materials if m.origin == "NON_ORIGINATING"]
    if foreign:
        assert request.operations == case.operations
        share = 100 if case.foreign_share_pct is None else case.foreign_share_pct
        assert sum(float(m.value or 0) for m in foreign) >= share


@_ANY_CASE
@given(product=_PRODUCT, first=_START, taps=st.lists(st.integers(0, 5), min_size=8, max_size=8))
async def test_a_yes_never_rests_on_a_value_that_nobody_gave(
    services: Services, product: str, first: str, taps: list[int]
) -> None:
    case = start(product, STARTS[first])
    for tap in taps:
        finding = (await _examine(services, case)).finding
        if finding.question is None:
            assert finding.case is not None
            if finding.case.verdict == "QUALIFIES":
                await _assert_backed(services, finding.case)
            return
        options = answers(finding)
        case = options[tap % len(options)][1]
    pytest.fail("the conversation does not end")


@_ANY_CASE
@given(product=_PRODUCT, first=_START)
async def test_every_question_can_change_the_verdict(services: Services, product: str, first: str) -> None:
    steps = [step async for step in walk(services, start(product, STARTS[first]))]
    verdicts = {s.path: s.finding.case.verdict for s in steps if s.finding.case and not s.finding.question}
    for step in steps:
        if step.finding.question is None:
            continue
        depth = len(step.path)
        reachable = {
            verdict
            for path, verdict in verdicts.items()
            if path[:depth] == step.path and path[depth] != "I am not sure"
        }
        assert len(reachable) > 1, (step.path, step.finding.question.text.en, reachable)


@pytest.mark.parametrize("product", PRODUCTS)
async def test_nobody_is_asked_twice_or_more_than_four_times(services: Services, product: str) -> None:
    async for step in walk(services, start(product, CaseFacts())):
        assert len(step.path) <= 4
        if (question := step.finding.question) and step.finding.case:
            assert question.id not in step.finding.case.unsure
            assert len(question.choices) <= 4
            assert question.choices[-1].facts.unsure == [question.id]
            _assert_translated(question)


def _assert_translated(question: NextQuestion) -> None:
    for text in [question.text, *(choice.label for choice in question.choices)]:
        # Names from the product list and material names have no Tamil translation yet.
        assert "{" not in f"{text.en}{text.hi}{text.ta}"
    for text in [question.text, question.why]:
        assert re.search("[\u0900-\u097f]", text.hi)
        assert re.search("[\u0b80-\u0bff]", text.ta)


# --- the result in words ------------------------------------------------------------------------------------------------


async def test_the_result_states_the_codes_of_the_materials(services: Services) -> None:
    result = (await _examine(services, start(*SAID["bags with Chinese zips"][:2]))).finding.result
    assert result is not None
    assert "zip (HS 960711): China" in [fact.value for fact in result.facts]


async def test_calculated_extremes_are_not_shown_as_facts(services: Services) -> None:
    """The engine got a price of 100. Nobody may read that as an amount of the user."""
    for product, facts, _ in SAID.values():
        result = (await _examine(services, start(product, facts))).finding.result
        assert result is not None
        assert not [fact.value for fact in result.facts if re.search(r"\b(100|100\.00) ?%?", fact.value)]
        assert not any(result.data["figures"].values())


async def test_an_open_result_says_what_to_find_out(services: Services) -> None:
    step = await _talk(services, start("T-shirts", CaseFacts()), "Only cutting and sewing", "I am not sure")
    result = step.finding.result
    assert result is not None
    todo = [fact for fact in result.facts if fact.label == "Find out"]
    assert [fact.value for fact in todo] == ["Ask your supplier in which country the material was made."]
    assert "सप्लायर" in todo[0].value_hi
    assert "சப்ளையரிடம்" in todo[0].value_ta


async def test_eu_material_counts_but_needs_proof(services: Services) -> None:
    result = (await _examine(services, start(*SAID["sews fabric from Italy"][:2]))).finding.result
    assert result is not None
    assert any("prove the origin of: fabric" in fact.value for fact in result.facts)


async def test_a_material_that_no_code_clearly_fits_is_asked_and_not_guessed(services: Services) -> None:
    facts = CaseFacts(
        operations=["OTHER_SUBSTANTIAL"], materials=[Material(name="mirror work", origin="other")]
    )
    finding = (await _examine(services, start("steel bottles", facts))).finding
    assert finding.question is not None
    assert finding.question.id == "material_code"


async def test_without_a_product_there_is_nothing_to_check(services: Services) -> None:
    case = Case(product="T-shirts")
    assert production(case) is None
    finding = (await _examine(services, case)).finding
    assert finding.result is None
    assert finding.question is None


async def test_a_saved_product_never_becomes_a_yes_that_we_did_not_give(services: Services) -> None:
    async for step in walk(services, start("T-shirts", CaseFacts())):
        case = step.finding.case
        if step.finding.question is None and case and case.verdict != "QUALIFIES":
            request = production(case)
            assert request is not None
            answer = await services.engine.evaluate(request.model_dump(mode="json", exclude_none=True))
            assert answer["verdict"] != "QUALIFIES", step.path


# --- estimates, other questions and suggestions -------------------------------------------------------------------------


async def test_a_first_estimate_needs_only_the_product(services: Services) -> None:
    case = await with_assumptions(services, Case(product="cotton T-shirts", hs_code="610910"))
    assert (case.destination, case.value_eur) == ("DE", 10_000)
    assert {name for name, source in case.known_from.items() if source == "assumed"} >= {
        "destination",
        "value_eur",
    }


async def test_an_estimate_keeps_what_the_user_said(services: Services) -> None:
    said = merge(Case(hs_code="610910"), CaseFacts(destination="FR", value_eur=500, net_weight_kg=40), "said")
    case = await with_assumptions(services, said)
    assert (case.destination, case.value_eur, case.net_weight_kg) == ("FR", 500, 40)


async def test_the_product_question_offers_the_closest_products(services: Services) -> None:
    assert ask_product().choices == []
    hits = await services.products.search("shirts", 6)
    question = ask_product(hits)
    assert len(question.choices) == 4
    assert question.choices[0].facts.hs_code == hits[0].product.hs6


def test_the_statement_asks_one_detail_at_a_time() -> None:
    case, asked = Case(hs_code="610910"), []
    for facts in (
        CaseFacts(invoice_number="LK-7"),
        CaseFacts(invoice_date=date(2027, 3, 1)),
        CaseFacts(place="Tiruppur"),
        CaseFacts(business_name="Lotus Knits"),
    ):
        question = ask_statement_details(case)
        assert question is not None
        assert "photo" in question.why.en
        asked.append(question.id)
        case = merge(case, facts, "said")
    assert asked == ["invoice_number", "invoice_date", "place", "business_name"]
    assert ask_statement_details(case) is None


def test_suggestions_follow_the_state_of_the_case() -> None:
    case = Case(hs_code="610910", destination="FR")
    assert suggestions(Case(), []) == []
    assert [s.topic for s in suggestions(case, ["duty"])] == ["origin", "cost", "requirements"]
    passed = case.model_copy(update={"verdict": "QUALIFIES"})
    assert [s.topic for s in suggestions(passed, ["cost"])] == ["statement", "requirements", "plan"]
    assert suggestions(passed, ["cost"])[-1].link == "/my/plans?code=610910&to=FR"
