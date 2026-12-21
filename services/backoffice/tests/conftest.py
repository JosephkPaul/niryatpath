# ruff: noqa: E402 - Django has to be set up before its models can be imported
"""The API's own models create the tables and the rows, so these tests notice when both sides drift apart."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest

os.environ["DJANGO_SETTINGS_MODULE"] = "niryat_office.settings"
os.environ["OFFICE_DEBUG"] = "true"
os.environ.pop("OFFICE_DATABASE_URL", None)

import django

django.setup()

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import setup_test_environment
from niryat_api.database import models as api
from niryat_api.database.base import utc_now
from niryat_office.desk.models import Answer, Exporter, Note
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

setup_test_environment()
Add = Callable[..., None]


@pytest.fixture(scope="session")
def database(tmp_path_factory: pytest.TempPathFactory) -> str:
    """One SQLite file that Django and SQLAlchemy both use."""
    path = str(tmp_path_factory.mktemp("office") / "office.db")
    connection.close()
    settings.DATABASES["default"]["NAME"] = connection.settings_dict["NAME"] = path
    engine = create_engine(f"sqlite:///{path}")
    api.Base.metadata.create_all(engine)
    engine.dispose()
    call_command("migrate", verbosity=0)
    return path


@pytest.fixture
def add(database: str) -> Iterator[Add]:
    """Stores rows of the API. Afterwards every table is empty again."""
    engine = create_engine(f"sqlite:///{database}")

    def store(*rows: api.Base) -> None:
        with Session(engine) as session, session.begin():
            for row in rows:
                session.add(row)
                session.flush()  # in the given order, because of the foreign keys

    yield store
    engine.dispose()
    with connection.constraint_checks_disabled(), connection.cursor() as cursor:
        for table in connection.introspection.table_names(cursor):
            if table.startswith(("desk_", "django_admin")) or table in api.Base.metadata.tables:
                cursor.execute(f'DELETE FROM "{table}"')  # noqa: S608 - names come from the database
    User.objects.all().delete()


def _staff(role: str) -> Client:
    user = User.objects.create_user(role.lower(), password=uuid.uuid4().hex, is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def reviewer(add: Add) -> Client:
    return _staff("Reviewers")


@pytest.fixture
def support(add: Add) -> Client:
    return _staff("Support")


@pytest.fixture
def exporter(add: Add) -> Exporter:
    add(api.User(email="asha@example.com", name="Asha", locale="hi", password_hash="x"))
    return Exporter.objects.get()


@pytest.fixture
def bad_answer(add: Add, exporter: Exporter) -> Answer:
    chat, now = uuid.uuid4(), utc_now()
    details = {
        "outcome": "answered",
        "topics": ["duty"],
        "product_code": "610910",
        "results": [{"title": "EU duty", "facts": [{"label": "Duty today", "value": "9.6 %"}]}],
        "sources": [{"number": 1, "url": "https://eur-lex.europa.eu/x", "title": "GSP", "heading": "Today"}],
    }
    add(
        api.Conversation(id=chat, user_id=exporter.pk, title="Duty"),
        api.ChatMessage(
            conversation_id=chat, role="user", text="What is the duty?", created_at=now - timedelta(minutes=1)
        ),
        api.ChatMessage(
            conversation_id=chat,
            role="assistant",
            text="It is <b>9.6 %</b>.",
            details=details,
            rating=-1,
            comment="I wanted the duty of 2028",
            created_at=now,
        ),
    )
    return Answer.objects.get()


@pytest.fixture
def note(add: Add) -> Note:
    add(
        api.KnowledgePassage(
            id="gsp-today#1",
            note_id="gsp-today",
            title="GSP today",
            heading="What applies now",
            text="Text",
            topics=["duty"],
            hs=[],
            confidence="high",
            sources=[
                {"title": "Regulation 978/2012", "url": "https://eur-lex.europa.eu/eli/reg/2012/978/oj"}
            ],
            content_hash="a" * 64,
        )
    )
    return Note.objects.get()
