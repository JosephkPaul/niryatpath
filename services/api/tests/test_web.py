"""The API can serve the built web app, so that a local installation needs only one address."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from niryat_api.errors import install_error_handlers
from niryat_api.main import _serve_web


@pytest.fixture
def web(tmp_path: Path) -> TestClient:
    (tmp_path / "secret.txt").write_text("not for the web")
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>NiryatPath</title>")
    (dist / "assets" / "app-1a2b.js").write_text("export {}")
    app = FastAPI()
    install_error_handlers(app)
    _serve_web(app, dist)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", "/products/610910", "/my/documents"])
def test_pages_of_the_app_get_the_same_document(web: TestClient, path: str) -> None:
    answer = web.get(path)
    assert "NiryatPath" in answer.text
    assert answer.headers["cache-control"] == "no-cache"  # a new release must show at once
    assert web.head(path).status_code == 200


def test_assets_are_cached_forever_because_their_names_change(web: TestClient) -> None:
    assert "immutable" in web.get("/assets/app-1a2b.js").headers["cache-control"]


def test_files_outside_the_folder_and_unknown_endpoints_stay_hidden(web: TestClient) -> None:
    assert "not for the web" not in web.get("/%2e%2e/secret.txt").text
    missing = web.get("/api/v1/unknown")
    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"


async def test_only_our_own_page_may_use_the_microphone_and_the_camera(client: httpx.AsyncClient) -> None:
    headers = (await client.get("/api/v1/assistant/abilities")).headers
    assert headers["permissions-policy"] == "microphone=(self), camera=(self)"
    assert "default-src 'self'" in headers["content-security-policy"]
