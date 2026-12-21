"""Turns reviewed answers into cases for the evaluation, so that a mistake is not made twice."""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

import yaml
from django.core.management.base import BaseCommand

from niryat_office.desk.models import AnswerReview


class Command(BaseCommand):
    help = "Write reviewed answers with a test question in the format of evals/questions.yaml."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("target", type=Path)

    def handle(self, *_: Any, target: Path, **options: Any) -> None:
        reviews = AnswerReview.objects.exclude(test_question="").select_related("answer").order_by("pk")
        cases = []
        for review in reviews:
            details = review.answer.details
            case: dict[str, Any] = {
                "id": f"feedback-{review.pk}",
                "question": review.test_question,
                "topics": details.get("topics", []),
                "facts": review.expected_facts.splitlines(),
            }
            if details.get("product_code") and review.verdict != AnswerReview.Verdict.WRONG_PRODUCT:
                case["product"] = details["product_code"]
            cases.append(case)
        target.write_text(yaml.safe_dump(cases, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.stdout.write(f"{len(cases)} cases written to {target}")
