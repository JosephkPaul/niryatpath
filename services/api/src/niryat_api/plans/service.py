"""Runs one plan job from the request to the stored document."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog

from niryat_api.assistant.toolbox import Toolbox
from niryat_api.cloud import metrics
from niryat_api.database.models import UsageEvent
from niryat_api.errors import NotFound
from niryat_api.llm.budget import is_spent
from niryat_api.llm.provider import model_name
from niryat_api.llm.usage import Usage
from niryat_api.plans.builder import collect_evidence, write_plan
from niryat_api.plans.schemas import PlanDocument, PlanRequest
from niryat_api.services import Services
from niryat_api.settings import LlmProvider

log = structlog.get_logger()
#: A crew talks to its model a dozen times. On a laptop that takes many minutes, and in a trial a small model turned "a duty of
#: 9.6 %" into "a cut of 9.6 %", which no check of numbers can find. The rules need no second and make no such mistake.
WITHOUT_CREW: frozenset[LlmProvider] = frozenset({"offline", "ollama"})


async def _may_use_model(services: Services) -> bool:
    if services.settings.llm_provider in WITHOUT_CREW:
        return False
    async with services.database.session() as session:
        return not await is_spent(services.settings, session)


async def _record(services: Services, user_id: uuid.UUID, used: Usage) -> None:
    async with services.database.session() as session:
        session.add(
            UsageEvent(
                user_id=user_id,
                day=datetime.now(UTC).date(),
                kind="plan",
                model=used.model,
                input_tokens=used.input_tokens,
                output_tokens=used.output_tokens,
                cost_usd=float(used.cost_usd),
            )
        )
    if services.settings.environment == "cloud":
        metrics.emit("cloud", ModelCostUsd=float(used.cost_usd))


async def create_plan(services: Services, user_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
    request = PlanRequest.model_validate(payload)
    product = services.products.get(request.product_code)
    if product is None:
        raise NotFound("There is no such product group.")
    toolbox, start = Toolbox(services), services.settings.entry_into_force
    evidence = await collect_evidence(toolbox, request)
    plan, written_by, checks = write_plan(evidence, request, start), "rules", list[str]()
    if await _may_use_model(services):
        from niryat_api.plans.crew import create_llm, run_crew  # CrewAI takes seconds to import

        llm = create_llm(services.settings)
        try:
            plan = await run_crew(llm, toolbox, request, evidence, product=product.name, start=start)
            written_by = "crew"
        except (
            Exception
        ) as error:  # the plan of the rules is complete, so the user still gets a good document
            log.warning("crew_failed", error=f"{type(error).__name__}: {error}"[:300])
            checks.append("The AI crew could not finish, so this plan was written by rules.")
        # Failed runs cost money too.
        tokens = llm.get_token_usage_summary()
        used = Usage(model_name(services.settings), tokens.prompt_tokens, tokens.completion_tokens)
        await _record(services, user_id, used)
    document = PlanDocument.model_validate(
        {
            "product_code": request.product_code,
            "product_name": product.name,
            "destination": request.destination,
            "plan": plan,
            "evidence": evidence,
            "written_by": written_by,
            "checks": checks,
        }
    )
    return document.model_dump(mode="json")
