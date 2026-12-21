"""Screens for the staff. Rows of the API are mostly read-only; every change is written to Django's admin log."""

from __future__ import annotations

from typing import Any

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString

from niryat_office.desk.models import Answer, AnswerReview, Exporter, NewsItem, Note, NoteCheck, Task

NOTHING = SafeString("-")


class ApiTableAdmin(admin.ModelAdmin):
    """Rows come from the API, so nobody adds or deletes them here."""

    change_form_template = "desk/change_form.html"
    editable: tuple[str, ...] = ()

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> list[str]:
        return [name for name in self.fields or () if name not in self.editable]


class RatingFilter(admin.SimpleListFilter):
    title, parameter_name = "rating", "rating"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list[tuple[str, str]]:
        return [("down", "Not helpful"), ("up", "Helpful")]

    def queryset(self, request: HttpRequest, rows: QuerySet[Answer]) -> QuerySet[Answer]:
        return {"down": rows.filter(rating__lt=0), "up": rows.filter(rating__gt=0)}.get(
            self.value() or "", rows
        )


class ReviewFilter(admin.SimpleListFilter):
    title, parameter_name = "review", "review"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list[tuple[str, str]]:
        return [("open", "Open"), ("done", "Done")]

    def queryset(self, request: HttpRequest, rows: QuerySet[Answer]) -> QuerySet[Answer]:
        if self.value() is None:
            return rows
        return rows.filter(review__isnull=self.value() == "open")


class ReviewInline(admin.StackedInline):
    model = AnswerReview
    can_delete = False
    verbose_name_plural = "Your review"


@admin.register(Answer)
class AnswerAdmin(ApiTableAdmin):
    list_display = ("question", "stars", "comment", "outcome", "verdict", "created_at")
    list_filter = (RatingFilter, ReviewFilter, "created_at")
    search_fields = ("text", "comment")
    fields = ("question", "answer_text", "facts", "sources", "stars", "comment", "created_at")
    inlines = (ReviewInline,)
    list_select_related = ("review",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Answer]:
        return Answer.objects.with_question()

    @admin.display(description="question")
    def question(self, answer: Answer) -> str:
        return getattr(answer, "question", None) or "-"

    @admin.display(description="answer")
    def answer_text(self, answer: Answer) -> SafeString:
        return format_html('<div class="answer">{}</div>', answer.text)

    @admin.display(description="rating", ordering="rating")
    def stars(self, answer: Answer) -> str:
        return {1: "Helpful", -1: "Not helpful"}.get(answer.rating or 0, "-")

    @admin.display
    def outcome(self, answer: Answer) -> str:
        return str(answer.details.get("outcome", "-"))

    @admin.display(description="review")
    def verdict(self, answer: Answer) -> str:
        review = getattr(answer, "review", None)
        return review.get_verdict_display() if review else "-"

    @admin.display
    def facts(self, answer: Answer) -> SafeString:
        rows = [
            (result["title"], fact["label"], fact["value"])
            for result in answer.details.get("results", [])
            for fact in result["facts"]
        ]
        return format_html_join("", "<div>{}: {} = <b>{}</b></div>", rows) or NOTHING

    @admin.display
    def sources(self, answer: Answer) -> SafeString:
        rows = [
            (source["number"], source["url"], source["title"], source["heading"])
            for source in answer.details.get("sources", [])
        ]
        return format_html_join("", '<div>[{}] <a href="{}">{}: {}</a></div>', rows) or NOTHING

    def save_formset(self, request: HttpRequest, form: Any, formset: Any, change: bool) -> None:
        for review in formset.save(commit=False):
            review.reviewer = request.user
            review.save()
        formset.save_m2m()


class CheckFilter(admin.SimpleListFilter):
    title, parameter_name = "check", "check"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list[tuple[str, str]]:
        return [("open", "Needs a check"), ("done", "Checked")]

    def queryset(self, request: HttpRequest, rows: QuerySet[Note]) -> QuerySet[Note]:
        return rows if self.value() is None else rows.filter(is_checked=self.value() == "done")


@admin.register(Note)
class NoteAdmin(ApiTableAdmin):
    list_display = ("id", "title", "heading", "confidence", "checked", "last_check")
    list_filter = (CheckFilter, "confidence", "title")
    search_fields = ("title", "heading", "text")
    fields = ("title", "heading", "note_text", "links", "confidence", "last_check")
    actions = ("mark_as_checked",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Note]:
        return Note.objects.with_check()

    @admin.display(boolean=True)
    def checked(self, note: Note) -> bool:
        return bool(getattr(note, "is_checked", False))

    @admin.display(description="last check")
    def last_check(self, note: Note) -> Any:
        return getattr(note, "last_check", None)

    @admin.display(description="text")
    def note_text(self, note: Note) -> SafeString:
        return format_html('<div class="answer">{}</div>', note.text)

    @admin.display(description="official sources")
    def links(self, note: Note) -> SafeString:
        rows = [
            (source.get("url", ""), source.get("title", source.get("url", ""))) for source in note.sources
        ]
        return format_html_join("", '<div><a href="{}">{}</a></div>', rows)

    @admin.action(description="I compared these notes with their sources today", permissions=["change"])
    def mark_as_checked(self, request: HttpRequest, notes: QuerySet[Note]) -> None:
        checks = [
            NoteCheck(note_id=note.pk, content_hash=note.content_hash, checked_by=request.user)
            for note in notes
        ]
        NoteCheck.objects.bulk_create(checks)
        self.log_changes(request, notes, "Checked against the sources")
        self.message_user(request, f"{len(checks)} notes are checked.", messages.SUCCESS)

    def log_changes(self, request: HttpRequest, rows: QuerySet[Any], text: str) -> None:
        for row in rows:
            self.log_change(request, row, text)


@admin.register(NewsItem)
class NewsAdmin(ApiTableAdmin):
    editable = ("status", "comment")
    list_display = ("title", "source", "published_on", "about", "status")
    list_filter = ("status", "source", "published_on")
    search_fields = ("title",)
    fields = ("title", "link", "source", "published_on", "about", "seen_at", "status", "comment")
    actions = ("ignore",)

    @admin.display
    def about(self, item: NewsItem) -> str:
        return ", ".join(item.topics)

    @admin.display
    def link(self, item: NewsItem) -> SafeString:
        return format_html('<a href="{}" rel="noreferrer">{}</a>', item.url, item.url)

    @admin.action(description="These are not relevant for exporters", permissions=["change"])
    def ignore(self, request: HttpRequest, items: QuerySet[NewsItem]) -> None:
        for item in items:
            self.log_change(request, item, "Marked as not relevant")
        self.message_user(
            request, f"{items.update(status=NewsItem.Status.IGNORED)} items ignored.", messages.SUCCESS
        )


@admin.register(Task)
class TaskAdmin(ApiTableAdmin):
    list_display = ("kind", "status", "attempts", "error", "created_at", "finished_at")
    list_filter = ("status", "kind")
    fields = ("kind", "status", "attempts", "error", "created_at", "run_after", "finished_at")
    actions = ("try_again",)

    @admin.action(description="Try again", permissions=["change"])
    def try_again(self, request: HttpRequest, jobs: QuerySet[Task]) -> None:
        failed = jobs.filter(status="failed")
        for job in failed:
            self.log_change(request, job, "Queued again")
        count = failed.update(
            status="queued", attempts=0, error=None, finished_at=None, run_after=timezone.now()
        )
        self.message_user(request, f"{count} jobs will run again.", messages.SUCCESS)


@admin.register(Exporter)
class ExporterAdmin(ApiTableAdmin):
    """Support can find an account and lock it. Products and documents of exporters are not visible here on purpose."""

    editable = ("is_active",)
    list_display = ("name", "email", "locale", "is_active", "created_at")
    list_filter = ("is_active", "locale")
    search_fields = ("name", "email")
    fields = ("name", "email", "locale", "is_active", "created_at")
