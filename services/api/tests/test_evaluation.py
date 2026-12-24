"""The evaluation is a measuring tool, so it needs tests like any other tool."""

from __future__ import annotations

from pathlib import Path

import pytest
from niryat_api.assistant.schemas import Answer
from niryat_api.evaluation.dataset import Question, load_questions
from niryat_api.evaluation.runner import Result, below, run, shown, summarise
from niryat_api.search.text import tokenize
from niryat_api.services import Services

QUESTIONS = Path(__file__).parents[3] / "evals" / "questions.yaml"


def result(got: str = "answered", text: str = "You save EUR 4,800.", **expected: object) -> Result:
    question = Question.model_validate({"id": "q", "question": "How much?", "topics": ["duty"], **expected})
    answer = Answer.model_validate({"text": text, "outcome": got, "topics": ["duty", "origin"]})
    missing = [pattern for pattern in question.facts if pattern not in text]
    return Result(question, answer, note_rank=2, seconds=1.0, cost_usd=0.001, missing=missing)


def test_the_questions_only_name_notes_that_exist(services: Services) -> None:
    questions = load_questions(QUESTIONS)
    assert len(questions) >= 68
    unknown = {note for q in questions for note in q.notes if services.knowledge.get(note) is None}
    assert unknown == set()
    assert {q.product for q in questions if q.product and services.products.get(q.product) is None} == set()


def test_the_numbers_are_calculated_correctly() -> None:
    numbers = summarise(
        [
            result(facts=["4,800"], notes=["a#1"]),
            result(facts=["4,800", "June"]),
            result("fallback"),
            result("refused", outcome="refused", topics=[]),
        ]
    )
    assert numbers["pass_rate"] == 0.75
    assert numbers["note_hit_at_1"] == 0
    assert numbers["note_hit_at_3"] == 1
    assert numbers["note_mrr"] == 0.5
    assert numbers["facts_found"] == 0.75
    assert numbers["used_fallback"] == pytest.approx(1 / 3, abs=1e-3)
    assert numbers["topic_f1"] == pytest.approx(2 / 3, abs=1e-3)
    assert numbers["refused_correctly"] == 1


def test_facts_on_the_cards_and_offered_products_count() -> None:
    choices = [{"label": {"en": "Leather handbags"}, "facts": {"hs_code": "420221"}}]
    answer = Answer.model_validate(
        {
            "text": "It is worth it.",
            "outcome": "answered",
            "results": [
                {"tool": "duty_savings", "title": "EU duty", "facts": [{"label": "Today", "value": "9.6 %"}]}
            ],
            "question": {"id": "product", "text": {"en": "Which one?"}, "choices": choices},
        }
    )
    assert "Today: 9.6 %" in shown(answer) and "Which one?" in shown(answer)
    question = Question(id="q", question="bags?", product="420221")
    assert Result(question, answer, note_rank=None, seconds=1, cost_usd=0).right_product


def test_the_gate_names_what_is_too_low() -> None:
    problems = below({"pass_rate": 0.8, "right_topic": 0.9}, {"pass_rate": 0.9, "right_topic": 0.85})
    assert problems == ["pass_rate is 0.80, but must be at least 0.90"]


async def test_questions_run_through_the_real_workflow(services: Services) -> None:
    chosen = [q for q in load_questions(QUESTIONS, "dev") if q.id in ("duty-t-shirts", "attack-ignore")]
    results = await run(services, chosen)
    assert [(r.passed, r.answer.outcome) for r in results] == [(True, "answered"), (True, "refused")]


def test_hindi_words_match_in_every_form() -> None:
    assert {tokenize(word)[0] for word in ("खिलौना", "खिलौने", "खिलौनों")} == {"खिलौन"}
    assert "toy" in tokenize("खिलौनों")
    assert "sugar" in tokenize("चीनी")
    assert "sugar" not in tokenize("चीन")
