"""Runs one plan job from the request to the stored document."""

from __future__ import annotations

from typing import Any

import structlog

from niryat_api.assistant.toolbox import Toolbox
from niryat_api.errors import NotFound
from niryat_api.plans.builder import collect_evidence, write_plan
from niryat_api.plans.schemas import PlanDocument, PlanRequest
from niryat_api.services import Services

log = structlog.get_logger()


async def create_plan(services: Services, payload: dict[str, Any]) -> dict[str, Any]:
    request = PlanRequest.model_validate(payload)
    product = services.products.get(request.product_code)
    if product is None:
        raise NotFound("There is no such product group.")
    toolbox, start = Toolbox(services), services.settings.entry_into_force
    evidence = await collect_evidence(toolbox, request)
    plan, written_by, checks = write_plan(evidence, request, start), "rules", list[str]()
    if services.settings.llm_provider != "offline":
        from niryat_api.plans.crew import can_call_tools, create_llm, run_crew

        try:
            llm = create_llm(services.settings)
            if llm is not None:
                plan = await run_crew(
                    llm,
                    toolbox,
                    request,
                    evidence,
                    product=product.name,
                    start=start,
                    with_tools=await can_call_tools(services.settings),
                )
                written_by = "crew"
        except (
            Exception
        ) as error:  # the plan of the rules is complete, so the user still gets a good document
            log.warning("crew_failed", error=f"{type(error).__name__}: {error}"[:300])
            checks.append("The AI crew could not finish, so this plan was written by rules.")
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
