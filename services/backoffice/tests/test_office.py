from __future__ import annotations

import io
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from django.apps import apps
from django.contrib.admin.models import LogEntry
from django.core.management import call_command
from django.test import Client
from django.utils import timezone
from niryat_api.database import models as api
from niryat_api.evaluation.dataset import load_questions
from niryat_office.desk.models import Answer, AnswerReview, Exporter, NewsItem, Note, NoteCheck, Task

Add = Callable[..., None]


def test_models_match_the_tables_of_the_api() -> None:
    """The API may rename a column in a migration. Then this fails, and not a screen of the back office."""
    for model in apps.get_app_config("desk").get_models():
        if model._meta.managed:
            continue
        table = api.Base.metadata.tables[model._meta.db_table]
        for field in model._meta.local_fields:
            assert field.column in table.columns, f"{table.name}.{field.column} does not exist"
            assert field.null == table.columns[field.column].nullable, f"{table.name}.{field.column}"


def test_no_migration_is_missing(add: Add) -> None:
    call_command("makemigrations", check=True, dry_run=True, stdout=io.StringIO())
    call_command("check", fail_level="WARNING", stdout=io.StringIO())


def test_start_page_counts_open_work(reviewer: Client, bad_answer: Answer, note: Note) -> None:
    page = reviewer.get("/").content.decode()
    assert "<strong>1</strong> bad answers to review" in page
    assert "<strong>1</strong> notes to check" in page
    assert "failed background jobs" not in page, "reviewers have no access to jobs"


def test_review_of_an_answer_becomes_an_evaluation_case(
    reviewer: Client, bad_answer: Answer, tmp_path: Path
) -> None:
    url = f"/desk/answer/{bad_answer.pk}/change/"
    page = reviewer.get(url).content.decode()
    assert "What is the duty?" in page and "Duty today = <b>9.6 %</b>" in page
    assert "&lt;b&gt;9.6 %&lt;/b&gt;" in page, "text of an answer must never become HTML"
    form = {"review-TOTAL_FORMS": 1, "review-INITIAL_FORMS": 0, "review-0-verdict": "wrong_facts"}
    facts = {
        "review-0-test_question": "What will the duty on T-shirts be in 2028?",
        "review-0-expected_facts": "(free",
    }
    assert "is not a valid pattern" in reviewer.post(url, form | facts).content.decode()
    facts["review-0-expected_facts"] = "0 ?%|free"
    assert reviewer.post(url, form | facts).status_code == 302
    assert AnswerReview.objects.get().reviewer.username == "reviewers"
    assert not Answer.objects.bad().open().exists()

    target = tmp_path / "cases.yaml"
    call_command("export_cases", str(target), stdout=io.StringIO())
    assert yaml.safe_load(target.read_text(encoding="utf-8"))[0]["facts"] == ["0 ?%|free"]
    case = load_questions(target)[0]  # the evaluation of the API can read it
    assert (case.product, case.topics) == ("610910", ["duty"])


def test_an_answer_without_facts_can_be_opened(reviewer: Client, exporter: Exporter, add: Add) -> None:
    chat = uuid.uuid4()
    question_back = api.ChatMessage(conversation_id=chat, role="assistant", text="Which product?", details={})
    add(api.Conversation(id=chat, user_id=exporter.pk, title="Hello"), question_back)
    page = reviewer.get(f"/desk/answer/{Answer.objects.get().pk}/change/")
    assert page.status_code == 200
    assert "Which product?" in page.content.decode()


def test_a_note_needs_a_new_check_when_it_changes_or_gets_old(reviewer: Client, note: Note) -> None:
    action = {"action": "mark_as_checked", "_selected_action": [note.pk]}
    assert reviewer.post("/desk/note/", action).status_code == 302
    assert not Note.objects.needs_check().exists()
    assert LogEntry.objects.get().object_repr == "GSP today: What applies now"
    NoteCheck.objects.update(checked_at=timezone.now() - timedelta(days=91))
    assert Note.objects.needs_check().exists(), "the check is too old"
    NoteCheck.objects.update(checked_at=timezone.now())
    Note.objects.update(content_hash="b" * 64)
    assert Note.objects.needs_check().exists(), "nobody has read the new text"


def test_only_published_news_reach_exporters(reviewer: Client, add: Add) -> None:
    for number in "01":
        url = f"https://eur-lex.europa.eu/{number}"
        add(api.WatchEvent(id=number * 32, source="EUR-Lex", url=url, title=f"Act {number}", topics=["duty"]))
    form = {"status": "published", "comment": "Rice is not affected.", "title": "Changed"}
    assert reviewer.post(f"/desk/newsitem/{'0' * 32}/change/", form).status_code == 302
    reviewer.post("/desk/newsitem/", {"action": "ignore", "_selected_action": ["1" * 32]})
    assert dict(NewsItem.objects.values_list("title", "status")) == {"Act 0": "published", "Act 1": "ignored"}


def test_support_can_lock_an_account_and_restart_a_job(support: Client, exporter: Exporter, add: Add) -> None:
    support.post(f"/desk/exporter/{exporter.pk}/change/", {"name": "Someone else"})
    exporter.refresh_from_db()
    assert (exporter.name, exporter.is_active) == ("Asha", False)
    add(
        api.Job(
            user_id=exporter.pk, kind="export_plan", status="failed", payload={}, error="Timeout", attempts=3
        )
    )
    job = Task.objects.get()
    support.post("/desk/task/", {"action": "try_again", "_selected_action": [str(job.pk)]})
    job.refresh_from_db()
    assert (job.status, job.attempts, job.error) == ("queued", 0, None)


@pytest.mark.parametrize("path", ["/desk/exporter/", "/desk/task/"])
def test_reviewers_cannot_see_accounts_or_jobs(reviewer: Client, path: str) -> None:
    assert reviewer.get(path).status_code == 403


def test_cost_report_has_a_running_total(support: Client, exporter: Exporter, add: Add) -> None:
    today = timezone.localdate()
    for days, cost in ((1, 0.5), (0, 0.25)):
        day = today - timedelta(days=days)
        add(
            api.UsageEvent(
                user_id=exporter.pk, day=day, kind="answer", model="claude-haiku-5-5", cost_usd=cost
            )
        )
    page = support.get("/cost/").content.decode()
    assert "0.7500" in page and "0.2500" in page


def test_pages_need_a_login(add: Add) -> None:
    assert Client().get("/cost/").status_code == 302
    assert Client().get("/healthz").content == b"ok"
