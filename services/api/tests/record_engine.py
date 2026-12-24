"""Records answers of the real rules engine for the tests that run without Java.

python services/api/tests/record_engine.py http://127.0.0.1:8081
"""

from __future__ import annotations

import asyncio
import gzip
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx
from journeys import walk_everything
from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.services import Services
from niryat_api.settings import Settings

COTTON_YARN = {
    "name": "Chinese cotton yarn",
    "hsCode": "520524",
    "origin": "NON_ORIGINATING",
    "role": "INPUT",
    "value": "2",
    "proofOfOrigin": False,
}
SHIRT = {
    "exWorksPrice": "5",
    "fobPrice": "5.5",
    "materials": [COTTON_YARN],
    "operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"],
}
FABRIC = {**COTTON_YARN, "name": "Chinese knitted fabric", "hsCode": "600622"}
SHIPMENT = {
    "goodsValue": 50000.0,
    "freight": 2000.0,
    "insurance": 200.0,
    "handling": 1500.0,
    "netWeightKg": 4000.0,
    "units": 20000.0,
    "vatPercent": 19.0,
    "dutyToday": {"percent": 12.0, "perHundredKg": 0.0},
    "dutyUnderAgreement": {"percent": 0.0, "perHundredKg": 0.0},
}
#: "Cotton T-shirts to Hamburg, 50000 euro", with the weight that the assistant assumes.
CHAT_SHIPMENT = {
    **SHIPMENT,
    "freight": 0.0,
    "insurance": 0.0,
    "handling": 0.0,
    "netWeightKg": 3113.0,
    "units": 1.0,
    "dutyToday": {"percent": 9.6, "perHundredKg": 0.0},
}
CASES = {
    "rules_610910": ("GET", "/v1/origin/rules/610910", None),
    "rules_030617": ("GET", "/v1/origin/rules/030617", None),
    "rules_091030": ("GET", "/v1/origin/rules/091030", None),
    "rules_420221": ("GET", "/v1/origin/rules/420221", None),
    "shirt_from_yarn": ("POST", "/v1/origin/evaluations", {"hsCode": "610910", **SHIRT}),
    "shirt_from_yarn_8_digits": ("POST", "/v1/origin/evaluations", {"hsCode": "61091000", **SHIRT}),
    "shirt_from_fabric": (
        "POST",
        "/v1/origin/evaluations",
        {"hsCode": "610910", **SHIRT, "materials": [FABRIC], "operations": ["MAKING_UP"]},
    ),
    "landed_cost_shirt": ("POST", "/v1/landed-costs", SHIPMENT),
    "landed_cost_chat": ("POST", "/v1/landed-costs", CHAT_SHIPMENT),
}


def record_cases(engine: str, folder: Path) -> None:
    """One readable file for each request that a test names."""
    for name, (method, path, body) in CASES.items():
        response = httpx.request(method, engine + path, json=body, timeout=10)
        case = {
            "method": method,
            "path": path,
            "body": body,
            "status": response.status_code,
            "response": response.json(),
        }
        text = json.dumps(case, ensure_ascii=False, indent=1)
        (folder / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")
        print(name, response.status_code)


class RecordingTransport(httpx.AsyncHTTPTransport):
    """Passes requests on and keeps the evaluations of origin."""

    def __init__(self) -> None:
        super().__init__()
        self.evaluations: dict[str, Any] = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        content = await response.aread()
        if request.url.path == "/v1/origin/evaluations":
            body = json.loads(request.content)
            answer = {"body": body, "status": response.status_code, "response": json.loads(content)}
            self.evaluations[json.dumps(body, sort_keys=True)] = answer
        headers = {"content-type": response.headers["content-type"]}
        return httpx.Response(response.status_code, content=content, headers=headers)


async def record_journeys(engine: str, folder: Path) -> None:
    """All conversations about origin in one packed file, because they need more than a thousand evaluations."""
    transport = RecordingTransport()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as state:
        settings = Settings(
            _env_file=None,
            environment="test",
            state_dir=Path(state),
            shared_dir=Path(state),
            embedder="hashing",
            llm_provider="offline",
            database_url="",
            run_worker=False,
            rules_engine_url=engine,
        )
        services = await Services.start(settings)
        await services.engine.close()
        services.engine = RulesEngine(settings, transport=transport)
        await walk_everything(services)
        await services.close()
    answers = [transport.evaluations[key] for key in sorted(transport.evaluations)]
    text = json.dumps(answers, ensure_ascii=False, separators=(",", ":"))
    # Without a time stamp the file only changes when an answer does.
    (folder / "evaluations.json.gz").write_bytes(gzip.compress(text.encode(), mtime=0))
    print("evaluations", len(answers))


def main(engine: str) -> None:
    folder = Path(__file__).parent / "recorded"
    folder.mkdir(exist_ok=True)
    record_cases(engine.rstrip("/"), folder)
    asyncio.run(record_journeys(engine, folder))


if __name__ == "__main__":
    main(sys.argv[1])
