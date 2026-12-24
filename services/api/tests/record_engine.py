"""Records answers of the real rules engine for the tests that run without Java."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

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
}


def main(engine: str) -> None:
    folder = Path(__file__).parent / "recorded"
    folder.mkdir(exist_ok=True)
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


if __name__ == "__main__":
    main(sys.argv[1])
