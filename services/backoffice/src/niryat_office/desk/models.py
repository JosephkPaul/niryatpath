"""Two kinds of tables: those of the API, which Django only uses (``managed = False``), and our own reviews."""

from __future__ import annotations

import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Exists, OuterRef, Q, Subquery
from django.db.models.functions import Now
from django.utils import timezone

# --- tables of the API. Alembic creates and changes them; tests compare these classes with the real tables. ----------


class Exporter(models.Model):
    id = models.UUIDField(primary_key=True)
    email = models.EmailField(max_length=320)
    name = models.CharField(max_length=200)
    locale = models.CharField(max_length=5)
    is_active = models.BooleanField(help_text="Turn this off to lock the account.")
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "users"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return self.name


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True)
    user = models.ForeignKey(Exporter, models.DO_NOTHING, related_name="conversations")
    title = models.CharField(max_length=200)
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "conversations"

    def __str__(self) -> str:
        return self.title


class Message(models.Model):
    id = models.UUIDField(primary_key=True)
    conversation = models.ForeignKey(Conversation, models.DO_NOTHING, related_name="messages")
    role = models.CharField(max_length=12)
    text = models.TextField()
    details = models.JSONField()
    rating = models.IntegerField(null=True)
    comment = models.CharField(max_length=1000, null=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "messages"

    def __str__(self) -> str:
        return self.text[:80]


class AnswerQuery(models.QuerySet["Answer"]):
    def with_question(self) -> AnswerQuery:
        asked = Message.objects.filter(
            conversation=OuterRef("conversation"), role="user", created_at__lte=OuterRef("created_at")
        ).order_by("-created_at")
        return self.annotate(question=Subquery(asked.values("text")[:1]))

    def bad(self) -> AnswerQuery:
        return self.filter(rating__lt=0)

    def open(self) -> AnswerQuery:
        return self.filter(review__isnull=True)


class AnswerManager(models.Manager["Answer"].from_queryset(AnswerQuery)):  # type: ignore[misc]
    def get_queryset(self) -> AnswerQuery:
        return super().get_queryset().filter(role="assistant")


class Answer(Message):
    """The answers among the messages."""

    objects = AnswerManager()

    class Meta:
        proxy = True
        ordering = ("-created_at",)


class NoteQuery(models.QuerySet["Note"]):
    def with_check(self) -> NoteQuery:
        since = timezone.now() - timedelta(days=settings.NOTE_CHECK_DAYS)
        checks = NoteCheck.objects.filter(note_id=OuterRef("pk"), content_hash=OuterRef("content_hash"))
        return self.annotate(
            is_checked=Exists(checks.filter(checked_at__gte=since)),
            last_check=Subquery(checks.order_by("-checked_at").values("checked_at")[:1]),
        )

    def needs_check(self) -> NoteQuery:
        return self.with_check().filter(is_checked=False)


class Note(models.Model):
    """One section of a knowledge note. The files in data/knowledge are the original."""

    id = models.CharField(primary_key=True, max_length=80)
    note_id = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    heading = models.CharField(max_length=300)
    text = models.TextField()
    confidence = models.CharField(max_length=12)
    sources = models.JSONField()
    content_hash = models.CharField(max_length=64)

    objects = NoteQuery.as_manager()

    class Meta:
        managed = False
        db_table = "ref_passages"
        ordering = ("id",)

    def __str__(self) -> str:
        return f"{self.title}: {self.heading}"


class NewsItem(models.Model):
    class Status(models.TextChoices):
        NEW = "new"
        PUBLISHED = "published", "Shown to exporters"
        IGNORED = "ignored", "Not relevant"

    id = models.CharField(primary_key=True, max_length=32)
    source = models.CharField(max_length=60)
    url = models.URLField(max_length=500)
    title = models.CharField(max_length=1000)
    topics = models.JSONField()
    published_on = models.DateField(null=True)
    status = models.CharField(max_length=12, choices=Status)
    comment = models.CharField(
        max_length=500, blank=True, help_text="What it means for exporters, in one or two plain sentences."
    )
    seen_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "watch_events"
        ordering = ("-published_on", "-seen_at")

    def __str__(self) -> str:
        return self.title


class Task(models.Model):
    id = models.UUIDField(primary_key=True)
    user = models.ForeignKey(Exporter, models.DO_NOTHING, related_name="+")
    kind = models.CharField(max_length=40)
    status = models.CharField(max_length=12)
    error = models.CharField(max_length=500, null=True)
    attempts = models.IntegerField()
    run_after = models.DateTimeField()
    created_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True)

    class Meta:
        managed = False
        db_table = "jobs"
        verbose_name = "background job"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.kind} ({self.status})"


class Usage(models.Model):
    id = models.UUIDField(primary_key=True)
    day = models.DateField()
    model = models.CharField(max_length=120)
    input_tokens = models.IntegerField()
    output_tokens = models.IntegerField()
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6)

    class Meta:
        managed = False
        db_table = "usage_events"

    def __str__(self) -> str:
        return f"{self.day} {self.model}"


# --- our own tables --------------------------------------------------------------------------------------------------


def check_patterns(value: str) -> None:
    for line in value.splitlines():
        try:
            re.compile(line)
        except re.error as error:
            raise ValidationError(f"{line!r} is not a valid pattern: {error}") from error


class AnswerReview(models.Model):
    """What a person thinks about an answer. A review with a test question becomes a case of the evaluation."""

    class Verdict(models.TextChoices):
        GOOD = "good", "The answer is right"
        WRONG_FACTS = "wrong_facts", "Wrong or missing facts"
        WRONG_PRODUCT = "wrong_product", "Wrong product"
        MISSING_NOTE = "missing_note", "We have no note about this"
        WORDING = "wording", "Right, but hard to understand"

    # No constraint in the database, so that the API can still delete an account with all its messages.
    answer = models.OneToOneField(Answer, models.CASCADE, db_constraint=False, related_name="review")
    verdict = models.CharField(max_length=20, choices=Verdict)
    comment = models.TextField(blank=True)
    test_question = models.CharField(
        max_length=500,
        blank=True,
        help_text="The question in your own words, without names or business details. It goes into the evaluation set.",
    )
    expected_facts = models.TextField(
        blank=True,
        validators=[check_patterns],
        help_text="One regular expression per line that a right answer must match.",
    )
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, editable=False)
    reviewed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=Q(expected_facts="") | ~Q(test_question=""), name="facts_need_a_test_question"
            ),
        )

    def __str__(self) -> str:
        return self.get_verdict_display()


class NoteCheck(models.Model):
    """Someone compared a note with its official sources. It counts only for the text that they read."""

    note_id = models.CharField(max_length=80)
    content_hash = models.CharField(max_length=64)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    checked_at = models.DateTimeField(db_default=Now())

    class Meta:
        indexes = (models.Index(fields=["note_id", "content_hash", "-checked_at"], name="note_check_latest"),)

    def __str__(self) -> str:
        return f"{self.note_id} on {self.checked_at:%d %b %Y}"
