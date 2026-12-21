from __future__ import annotations

from typing import Any

from django.apps import AppConfig
from django.db.models.signals import post_migrate

ROLES = {
    "Reviewers": [
        "view_answer",
        "change_answer",
        "add_answerreview",
        "change_answerreview",
        "view_answerreview",
        "view_note",
        "change_note",
        "view_newsitem",
        "change_newsitem",
    ],
    "Support": ["view_exporter", "change_exporter", "view_task", "change_task"],
}


def create_roles(sender: AppConfig, **_: Any) -> None:
    """Permissions exist only after the migrations, so the groups are filled here and not in a migration."""
    from django.contrib.auth.models import Group, Permission

    for name, codenames in ROLES.items():
        group, _created = Group.objects.get_or_create(name=name)
        group.permissions.set(
            Permission.objects.filter(content_type__app_label="desk", codename__in=codenames)
        )


class DeskConfig(AppConfig):
    name = "niryat_office.desk"
    verbose_name = "Desk"

    def ready(self) -> None:
        post_migrate.connect(create_roles, sender=self)
