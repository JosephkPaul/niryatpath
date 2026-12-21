"""What the origin pages need: rules in plain words, the steps to tick, and the check itself."""

from __future__ import annotations

import json
from decimal import Decimal
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, Field
from tradecore.reference import data_dir

from niryat_api.domain.rules_engine import RulesEngine

Origin = Literal["WHOLLY_OBTAINED", "ORIGINATING", "NON_ORIGINATING"]
Role = Literal["INPUT", "LINING", "RETAIL_PACKAGING", "ACCESSORY", "SHIPPING_PACKAGING"]


class MaterialInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    hs_code: str = Field(pattern=r"^\d{2,10}$")
    origin: Origin
    role: Role = "INPUT"
    value: Decimal = Field(ge=0, description="Customs value, in the same currency and quantity as the prices")
    weight_kg: Decimal | None = Field(default=None, ge=0)
    proof_of_origin: bool = False


class OriginCheckRequest(BaseModel):
    hs_code: str = Field(pattern=r"^\d{6,10}$")
    rule_id: str | None = None
    ex_works_price: Decimal | None = Field(default=None, gt=0)
    fob_price: Decimal | None = Field(default=None, gt=0)
    net_weight_kg: Decimal | None = Field(default=None, gt=0)
    materials: list[MaterialInput] = Field(min_length=1, max_length=200)
    operations: list[str] = Field(default_factory=list, max_length=60)


class Check(BaseModel):
    kind: str
    outcome: Literal["PASS", "REVIEW", "FAIL"]
    requirement: str
    explanation: str
    actual: float | None = None
    limit: float | None = None
    materials: list[str] = []


class Alternative(BaseModel):
    option: int
    outcome: Literal["PASS", "REVIEW", "FAIL"]
    checks: list[Check]
    tolerance: str | None = None


Verdict = Literal["QUALIFIES", "NEEDS_REVIEW", "DOES_NOT_QUALIFY"]


class RuleResult(BaseModel):
    rule_id: str
    condition: str
    text: str
    page: int
    verdict: Verdict
    alternatives: list[Alternative]


class NextStep(BaseModel):
    action: str
    option: int
    amount: float | None = None
    materials: list[str] = []
    text: str


class Figures(BaseModel):
    foreign_value: float
    foreign_share_of_ex_works: float | None = None
    qualifying_share_of_fob: float | None = None


class QuotaOption(BaseModel):
    verdict: Verdict
    tonnes_per_year: int
    statement_phrase: str
    alternatives: list[Alternative]


class OriginCheckResponse(BaseModel):
    hs_code: str
    verdict: Verdict
    criterion: Literal["WO", "PSR"] | None = None
    headline: str
    rules: list[RuleResult]
    figures: Figures
    next_steps: list[NextStep]
    unproven: list[str] = []
    quota_option: QuotaOption | None = None


class OperationInfo(BaseModel):
    code: str
    label: str
    label_hi: str
    help: str
    simple: bool


class RuleInfo(BaseModel):
    id: str
    condition: str
    text: str
    page: int
    options: list[str] = Field(description="Each option on its own is enough")


class OriginRulesResponse(BaseModel):
    hs_code: str
    rules: list[RuleInfo]
    operations: list[OperationInfo] = Field(description="Production steps that matter for this product")
    simple_operations: list[OperationInfo] = Field(description="Steps that never give origin (Article 3.5)")
    quota_tonnes: int | None
    needs_weight: bool


@cache
def _operations() -> dict[str, OperationInfo]:
    raw = json.loads((data_dir() / "reference" / "operations.json").read_text(encoding="utf-8"))
    return {
        row["code"]: OperationInfo(
            code=row["code"],
            label=row["label"],
            label_hi=row["labelHi"],
            help=row["help"],
            simple=row["simple"],
        )
        for row in raw
    }


_KIND_TEXT = {
    "WO": "The product is wholly obtained in India",
    "CC": "All foreign materials are from another chapter (first 2 digits)",
    "CTH": "All foreign materials are from another heading (first 4 digits)",
    "CTSH": "All foreign materials are from another subheading (6 digits)",
    "ANY_HEADING": "Foreign materials of any kind are allowed",
}


def _spec(codes: list[str]) -> str:
    return ", ".join(code.replace("-", " to ") for code in codes)


def _explain(requirement: dict[str, Any]) -> str:
    kind, codes = requirement["kind"], requirement.get("codes") or []
    pct = f"{requirement.get('pct', 0):g} %"
    match kind:
        case "CC" | "CTH" | "CTSH" if codes:
            return f"{_KIND_TEXT[kind]}, and none is from HS {_spec(codes)}"
        case "MAX_NOM":
            return f"Foreign materials cost at most {pct} of the ex-works price"
        case "MIN_QVC":
            return f"Indian and EU value is at least {pct} of the FOB price"
        case "WO_MATERIALS":
            return f"Everything from HS {_spec(codes)} is grown, caught or farmed in India or the EU"
        case "MAX_WEIGHT":
            what = f"Foreign materials of HS {_spec(codes)}" if codes else "Foreign materials"
            return f"{what} are at most {pct} of the weight"
        case "MAX_VALUE":
            what = f"Foreign materials of HS {_spec(codes)}" if codes else "All foreign materials together"
            return f"{what} cost at most {pct} of the ex-works price (or {requirement['pctFob']:g} % of the FOB price)"
        case "PROCESS":
            known = _operations()
            sets = (" and ".join(known[c].label.lower() for c in steps) for steps in requirement["anyOf"])
            return "Done in India or the EU: " + ", or ".join(sets)
        case "MANUAL":
            return f"Special condition: {requirement['text']}"
        case _:
            return _KIND_TEXT[kind]


def explain_requirement(requirement: dict[str, Any]) -> str:
    """One requirement of Annex 3-B in plain words, with its exception if it has one."""
    text = _explain(requirement)
    return f"{text} (exception: {relief})" if (relief := requirement.get("relief")) else text


def _options(rule: dict[str, Any]) -> list[str]:
    return ["; and ".join(explain_requirement(r) for r in option) for option in rule["alternatives"]]


async def origin_rules(engine: RulesEngine, code: str) -> OriginRulesResponse:
    found = await engine.rules(code)
    groups = [
        *(r["alternatives"] for r in found["rules"]),
        *([found["quota"]["alternatives"]] if found.get("quota") else []),
    ]
    requirements = [q for alternatives in groups for option in alternatives for q in option]
    codes = dict.fromkeys(c for q in requirements if q["kind"] == "PROCESS" for s in q["anyOf"] for c in s)
    known = _operations()
    return OriginRulesResponse(
        hs_code=found["hsCode"],
        rules=[
            RuleInfo(
                id=rule["id"],
                condition=rule["condition"],
                text=rule["text"],
                page=rule["page"],
                options=_options(rule),
            )
            for rule in found["rules"]
        ],
        operations=[known[c] for c in codes if c in known] + [known["OTHER_SUBSTANTIAL"]],
        simple_operations=[o for o in known.values() if o.simple],
        quota_tonnes=found["quota"]["tonnesPerYear"] if found.get("quota") else None,
        needs_weight=any(q["kind"] == "MAX_WEIGHT" for q in requirements)
        or code[:2] in {f"{n:02d}" for n in range(1, 25)},
    )


async def check_origin(engine: RulesEngine, request: OriginCheckRequest) -> OriginCheckResponse:
    result = await engine.evaluate(request.model_dump(mode="json", exclude_none=True))
    return OriginCheckResponse.model_validate(result)
