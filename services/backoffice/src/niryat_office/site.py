"""The admin site with a start page that shows what needs work, and a cost report."""

from __future__ import annotations

from datetime import timedelta

from django.contrib import admin
from django.db import connection
from django.http import HttpRequest, HttpResponse
from django.template.response import TemplateResponse
from django.urls import URLPattern, URLResolver, path, reverse
from django.utils import timezone

# A window function over grouped rows: Django's query builder cannot express that, and SQL can.
COST = """
SELECT
    day,
    model,
    count(*) AS calls,
    sum(input_tokens) AS input,
    sum(output_tokens) AS output,
    sum(cost_usd) AS cost,
    sum(sum(cost_usd)) OVER (ORDER BY day, model) AS total
FROM usage_events
WHERE day >= %s
GROUP BY day, model
ORDER BY day DESC, model DESC
"""


class OfficeSite(admin.AdminSite):
    site_header = site_title = "NiryatPath back office"
    index_title = "To do"
    index_template = "desk/index.html"

    def get_urls(self) -> list[URLPattern | URLResolver]:
        return [path("cost/", self.admin_view(self.cost), name="cost"), *super().get_urls()]

    def index(self, request: HttpRequest, extra_context: dict[str, object] | None = None) -> HttpResponse:
        from niryat_office.desk.models import Answer, NewsItem, Note, Task

        tiles = [
            (
                "desk.view_answer",
                Answer.objects.bad().open(),
                "bad answers to review",
                "answer",
                "rating=down&review=open",
            ),
            ("desk.view_note", Note.objects.needs_check(), "notes to check", "note", "check=open"),
            (
                "desk.view_newsitem",
                NewsItem.objects.filter(status="new"),
                "official news to read",
                "newsitem",
                "status__exact=new",
            ),
            (
                "desk.view_task",
                Task.objects.filter(status="failed"),
                "failed background jobs",
                "task",
                "status__exact=failed",
            ),
        ]
        todo = [
            {
                "count": rows.count(),
                "text": text,
                "url": f"{reverse(f'admin:desk_{name}_changelist')}?{query}",
            }
            for permission, rows, text, name, query in tiles
            if request.user.has_perm(permission)
        ]
        return super().index(request, {"todo": todo, **(extra_context or {})})

    def cost(self, request: HttpRequest) -> HttpResponse:
        """Tokens and cost of the last 30 days."""
        with connection.cursor() as cursor:
            cursor.execute(COST, [timezone.localdate() - timedelta(days=29)])
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor]
        context = {**self.each_context(request), "title": "Cost of the last 30 days", "rows": rows}
        return TemplateResponse(request, "desk/cost.html", context)
