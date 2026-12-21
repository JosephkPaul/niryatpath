"""Checks that the recorded answers in ``recorded/`` still match the real Java service.

Runs when ``NIRYAT_TEST_ENGINE_URL`` is set. CI sets it in the end-to-end job. To record again:
``uv run python services/api/tests/record_engine.py http://127.0.0.1:8081``
"""

import json
import os
from pathlib import Path

import httpx
import pytest

ENGINE = os.environ.get("NIRYAT_TEST_ENGINE_URL", "")
CASES = sorted((Path(__file__).parent / "recorded").glob("*.json"))


@pytest.mark.skipif(not ENGINE, reason="needs a running rules engine")
@pytest.mark.parametrize("path", CASES, ids=lambda path: path.stem)
def test_recording_is_still_true(path: Path) -> None:
    case = json.loads(path.read_text(encoding="utf-8"))
    response = httpx.request(case["method"], ENGINE + case["path"], json=case["body"], timeout=10)
    assert response.status_code == case["status"]
    assert response.json() == case["response"]
