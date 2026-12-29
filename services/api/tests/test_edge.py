"""What the live version adds: a key between its parts, embeddings from outside, and the texts for everybody."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from collections.abc import Callable

import httpx
import numpy as np
import pytest
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.errors import Unauthorized
from niryat_api.main import create_app
from niryat_api.search.cloudflare import FILES_MODEL, CloudflareEmbedder
from niryat_api.search.embedding import EmbeddingUnavailable, HashingEmbedder
from niryat_api.search.official import _name, load_guides, load_official, name_official
from niryat_api.search.postgres import PostgresSource
from niryat_api.security import read_token
from niryat_api.services import Services
from niryat_api.settings import Settings
from pydantic import SecretStr
from sqlalchemy import text
from tradecore.library import Document, DocumentPassage

KEY = "a-long-key-between-the-parts"


def _with_key(settings: Settings) -> Settings:
    return settings.model_copy(update={"edge_key": SecretStr(KEY)})


# --- the key ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "sent", "status"),
    [
        ("/healthz", None, 200),
        ("/readyz", None, 403),
        ("/api/v1/auth/me", None, 403),
        ("/api/v1/auth/me", "wrong", 403),
        ("/api/v1/auth/me", KEY, 401),  # inside, but not signed in
        ("/mcp", None, 403),
    ],
)
async def test_only_the_edge_reaches_the_api(
    settings: Settings, services: Services, path: str, sent: str | None, status: int
) -> None:
    app = create_app(_with_key(settings))
    app.state.services = services
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(path, headers={"x-niryat-edge": sent} if sent else {})
    assert response.status_code == status


async def test_the_rules_engine_gets_the_key(settings: Settings) -> None:
    seen: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-niryat-edge"))
        return httpx.Response(200, json={})

    for config in (settings, _with_key(settings)):
        engine = RulesEngine(config, transport=httpx.MockTransport(answer))
        await engine.rules("6109")
        await engine.close()
    assert seen == [None, KEY]


def test_a_session_of_the_edge_is_valid_here() -> None:
    """The Worker writes the same kind of token (edge/src/session.ts). Its test reads one that Python wrote."""
    person, secret, now = uuid.uuid4(), "s" * 40, int(time.time())

    def encode(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    claims = {"sub": str(person), "iat": now, "exp": now + 60, "aud": "niryat"}
    content = f"{encode(b'{"alg":"HS256","typ":"JWT"}')}.{encode(json.dumps(claims, separators=(',', ':')).encode())}"
    signature = encode(hmac.digest(secret.encode(), content.encode(), hashlib.sha256))
    assert read_token(f"{content}.{signature}", secret) == person
    with pytest.raises(Unauthorized):
        read_token(f"{content}.{signature}", "t" * 40)


# --- embeddings from Workers AI -----------------------------------------------------------------------------------------


def _embedder(
    settings: Settings, answer: Callable[[httpx.Request], httpx.Response], **options: str
) -> CloudflareEmbedder:
    config = settings.model_copy(
        update={"cloudflare_ai_url": "https://ai.example/run", "cloudflare_token": SecretStr("token")}
    )
    return CloudflareEmbedder(config, transport=httpx.MockTransport(answer), **options)


def test_embeddings_in_both_formats(settings: Settings) -> None:
    requests: list[tuple[str, dict[str, object]]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append((request.url.path, body))
        assert request.headers["authorization"] == "Bearer token"
        if "text" in body:
            return httpx.Response(
                200, json={"result": {"data": [[3.0, 4.0] for _ in body["text"]]}, "success": True}
            )
        return httpx.Response(200, json={"data": [{"embedding": [0.0, 2.0]} for _ in body["input"]]})

    matrix = _embedder(settings, answer).documents([f"text {n}" for n in range(120)])
    assert matrix.shape == (120, 2)
    assert np.allclose(matrix[119], [0.6, 0.8]), "vectors have the length one"
    assert [len(body["text"]) for _, body in requests] == [50, 50, 20]  # type: ignore[arg-type]
    assert requests[0][0] == "/run/@cf/baai/bge-small-en-v1.5"
    assert requests[0][1]["pooling"] == "cls"
    assert np.allclose(_embedder(settings, answer, model=FILES_MODEL).query("text"), [0, 1])
    assert "pooling" not in requests[-1][1]


def test_a_busy_model_is_asked_again_but_not_a_used_up_one(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda _: None)
    answers = [httpx.Response(503), httpx.Response(200, json={"data": [[1.0]]})]
    embedder = _embedder(settings, lambda _: answers.pop(0))
    assert embedder.query("text").tolist() == [1.0]

    calls: list[int] = []

    def used_up(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, json={"errors": [{"code": 3036, "message": "daily free allocation"}]})

    with pytest.raises(EmbeddingUnavailable):
        _embedder(settings, used_up).query("text")
    assert len(calls) == 1


# --- PostgreSQL ---------------------------------------------------------------------------------------------------------


async def test_search_goes_on_without_embeddings(settings: Settings, services: Services) -> None:
    if not settings.is_postgres:
        pytest.skip("needs NIRYAT_TEST_DATABASE_URL")

    class Broken(HashingEmbedder):
        def query(self, text: str) -> np.ndarray:
            raise EmbeddingUnavailable("used up")

    found = await PostgresSource(services.database, Broken(), "products").candidates("frozen shrimp", 10)
    assert found
    assert all(candidate.lexical_rank and not candidate.dense_rank for candidate in found)


def test_guides_can_be_cited_like_an_official_text() -> None:
    guides, passages = load_guides()
    names = {guide.id: _name(guide) for guide in guides}
    assert names["guide-first-steps"] == (
        "NiryatPath guide: First steps for new exporters (checked on 23 December 2026)"
    )
    assert all(name.startswith("NiryatPath guide: ") for name in names.values())
    # Without an address a text counts as somebody's own PDF.
    assert all(guide.link().startswith("https://") for guide in guides)
    assert {passage.document_id for passage in passages} == set(names)
    # On the laptop the assistant offers to look up a code. The live chat cannot do that.
    text_of = {passage.heading: passage.text for passage in passages}
    assert text_of["What is an HS code?"].endswith(
        "The code decides the duty, the origin rule and the EU rules."
    )
    assert not [text for text in text_of.values() if not text or re.search(r"\b(I|Tell me)\b", text)]


async def test_official_texts_are_loaded_once(settings: Settings, services: Services) -> None:
    if not settings.is_postgres:
        pytest.skip("needs NIRYAT_TEST_DATABASE_URL")
    treaty = Document(
        id="treaty",
        kind="agreement",
        title="Agreement: chapters 1 to 20",
        short_title="Agreement",
        publisher="Council",
        url="https://eu.example/a.pdf#page={page}",
        version="2026-01-01",
        licence="reuse",
    )
    law = treaty.model_copy(
        update={"id": "law", "kind": "eu-law", "short_title": "Law", "url": "https://eu.example/law#{anchor}"}
    )

    def passage(document: Document, **extra: object) -> DocumentPassage:
        values = {"id": f"{document.id}/1", "document_id": document.id, "place": "", "heading": "Article 1"}
        return DocumentPassage.model_validate(
            values | {"text": "Some words.", "topics": [], "hs": []} | extra
        )

    passages = [passage(treaty, page=64), passage(law, anchor="art_1"), passage(law, heading="Preamble")]
    data = ([treaty, law], passages)
    assert await load_official(services.database, HashingEmbedder(), *data)
    assert not await load_official(services.database, HashingEmbedder(), *data)
    assert await name_official(services.database, data[0]) == 0
    law = law.model_copy(update={"state": "applies from 1 August 2030"})
    assert await name_official(services.database, [treaty, law]) == 1
    async with services.database.session() as session:
        rows = await session.execute(
            text(
                "SELECT f.name, p.page, f.url || p.place AS url, f.status, f.owner_id FROM file_passages p"
                " JOIN files f ON f.id = p.file_id ORDER BY p.position"
            )
        )
        found = [tuple(row) for row in rows]
        await session.execute(text("DELETE FROM files WHERE owner_id IS NULL"))
    assert found == [
        (
            "Agreement: Chapters 1 to 20 (text of 1 January 2026)",
            64,
            "https://eu.example/a.pdf#page=64",
            "ready",
            None,
        ),
        ("Law (applies from 1 August 2030)", 0, "https://eu.example/law#art_1", "ready", None),
        ("Law (applies from 1 August 2030)", 0, "https://eu.example/law", "ready", None),
    ]
