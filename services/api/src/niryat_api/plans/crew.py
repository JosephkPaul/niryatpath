"""A CrewAI crew that writes an export plan.

Four specialists work one after the other. They start with facts that code has already collected, and may call more
tools. The last one returns a typed plan, and a guardrail rejects any number that is not in the evidence.
"""

# No "from __future__ import annotations" here: CrewAI reads the type hints of guardrails when the program runs.

import asyncio
import inspect
import os
from collections.abc import Awaitable, Callable
from datetime import date
from functools import partial
from typing import Any

# CrewAI reads these when it is imported. Usage data of a business must not leave the machine by default.
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")

import httpx
from crewai import LLM, Agent, BaseLLM, Crew, Process, Task
from crewai.tools import BaseTool
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, PrivateAttr

from niryat_api.assistant.agent import as_langchain_tool
from niryat_api.assistant.guard import check_answer
from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.llm.provider import model_name
from niryat_api.plans.schemas import ExportPlan, PlanRequest
from niryat_api.settings import Settings

TOOL_TIMEOUT_S = 60
MODEL_TIMEOUT_S = 300


class SharedTool(BaseTool):
    """Lets a crew, which runs in its own thread, call our async tools on the main event loop."""

    args_schema: type[BaseModel]
    _tool: StructuredTool = PrivateAttr()
    _loop: asyncio.AbstractEventLoop = PrivateAttr()
    _evidence: list[ToolResult] = PrivateAttr()

    def _run(self, **arguments: Any) -> str:
        call: Any = self._tool.coroutine(**arguments) if self._tool.coroutine else None
        text, artifact = asyncio.run_coroutine_threadsafe(call, self._loop).result(TOOL_TIMEOUT_S)
        if artifact:
            self._evidence.append(ToolResult.model_validate(artifact))
        return str(text)


def _shared(
    function: Callable[..., Awaitable[ToolResult]],
    loop: asyncio.AbstractEventLoop,
    evidence: list[ToolResult],
) -> SharedTool:
    source = as_langchain_tool(function)
    schema = source.args_schema
    if not (inspect.isclass(schema) and issubclass(schema, BaseModel)):
        raise TypeError(f"{source.name} has no typed arguments.")
    tool = SharedTool(name=source.name, description=source.description, args_schema=schema)
    tool._tool, tool._loop, tool._evidence = source, loop, evidence
    return tool


async def can_call_tools(settings: Settings) -> bool:
    """Ollama refuses tools for models that were not trained to call them. The crew then works with the facts alone."""
    if settings.llm_provider != "ollama":
        return True
    async with httpx.AsyncClient(base_url=settings.ollama_url, timeout=10) as http:
        answer = await http.post("/api/show", json={"model": model_name(settings)})
    return "tools" in answer.json().get("capabilities", [])


def _claude(name: str, client: Callable[[], Any], async_client: Callable[[], Any]) -> BaseLLM:
    """CrewAI reaches Bedrock and Databricks through older interfaces, which do not know the newest Claude models. Both
    also speak the language of the Claude API. So we use CrewAI's class for Claude and give it the right client."""
    from crewai.llms.providers.anthropic.completion import AnthropicCompletion

    class ClaudeInTheCloud(AnthropicCompletion):
        def _build_sync_client(self) -> Any:
            return client()

        def _build_async_client(self) -> Any:
            return async_client()

    return ClaudeInTheCloud(model=name, max_tokens=8000)


def create_llm(settings: Settings) -> BaseLLM:
    """CrewAI has its own model classes. The settings are the same as for the assistant."""
    name = model_name(settings)
    match settings.llm_provider:
        case "offline":
            raise ValueError("A crew needs a model.")
        case "bedrock":
            from anthropic import AnthropicBedrockMantle, AsyncAnthropicBedrockMantle

            place: dict[str, Any] = {"aws_region": settings.aws_region, "timeout": MODEL_TIMEOUT_S}
            return _claude(
                name, partial(AnthropicBedrockMantle, **place), partial(AsyncAnthropicBedrockMantle, **place)
            )
        case "databricks":
            from niryat_api.llm.databricks import async_claude, claude

            return _claude(name, partial(claude, MODEL_TIMEOUT_S), partial(async_claude, MODEL_TIMEOUT_S))
        case "ollama":
            return LLM(
                model=f"ollama/{name}",
                base_url=settings.ollama_url,
                temperature=0,
                timeout=MODEL_TIMEOUT_S,
                context_window_size=8192,
            )
        case provider:
            return LLM(model=f"{provider}/{name}", max_tokens=8000, timeout=MODEL_TIMEOUT_S)


def build_crew(llm: BaseLLM, tools: dict[str, SharedTool], check: Callable[[Any], tuple[bool, Any]]) -> Crew:
    def agent(role: str, goal: str, backstory: str, *names: str) -> Agent:
        return Agent(
            role=role,
            goal=goal,
            backstory=backstory,
            llm=llm,
            tools=[tools[name] for name in names if name in tools],
            allow_delegation=False,
            max_iter=4,
            verbose=False,
        )

    analyst = agent(
        "EU market analyst",
        "Judge whether the EU market is worth the effort for this product",
        "You have advised Indian exporters for years. You trust statistics, not hopes.",
        "market_position",
        "best_opportunities",
    )
    customs = agent(
        "Customs and origin specialist",
        "Explain duty savings and the origin rule so that a business owner can act on them",
        "You know the India-EU agreement by heart. You never promise a duty rate before the agreement is in force.",
        "duty_savings",
        "origin_rule",
        "search_notes",
    )
    adviser = agent(
        "EU product rules adviser",
        "Name the EU rules that can stop a shipment, the most dangerous first",
        "You have seen containers sent back because of one missing test report.",
        "eu_requirements",
        "search_notes",
    )
    editor = agent(
        "Export plan editor",
        "Turn the reports of your colleagues into one short plan that a busy owner will follow",
        "You write in simple words and short sentences. You never add a number that your colleagues did not report.",
    )

    facts = "Checked facts:\n{facts}\n\nUse only these facts and the results of your tools. Copy numbers exactly.\n\n"
    market = Task(
        description=facts
        + "Describe the EU market for {product} and India's position. Is it worth the effort?",
        expected_output="4 to 6 sentences with the numbers that support your judgement",
        agent=analyst,
    )
    duty = Task(
        description=facts
        + "Explain for {product}: duty today, duty under the agreement (expected from {start}), and what"
        " the product must fulfil to count as Indian.",
        expected_output="Two short paragraphs: duty and price, then origin",
        agent=customs,
    )
    rules = Task(
        description=facts + "Which EU rules matter most for {product} going to {destination}?",
        expected_output="3 to 6 rules, one sentence each, the ones that can stop a shipment first",
        agent=adviser,
    )
    plan = Task(
        description="Write the export plan for {product} to {destination} from the three reports. Today is {today}.",
        expected_output="A complete export plan",
        agent=editor,
        context=[market, duty, rules],
        output_pydantic=ExportPlan,
        guardrail=check,
        guardrail_max_retries=1,
    )
    return Crew(
        agents=[analyst, customs, adviser, editor],
        tasks=[market, duty, rules, plan],
        process=Process.sequential,
        verbose=False,
    )


def _text(plan: ExportPlan) -> str:
    steps = [f"{step.when}: {step.action}. {step.why}" for step in plan.steps]
    return "\n".join([plan.summary, plan.market, plan.price, plan.origin, *plan.rules, *steps, *plan.risks])


def check_plan(plan: ExportPlan, evidence: list[ToolResult], request: PlanRequest) -> list[str]:
    context = (
        f"{request.product_code} {request.yearly_value_eur or ''} {date.today().year} {date.today().year + 1}"
    )
    problems = check_answer(_text(plan), question=context, results=evidence, sources=[])
    rival = next((f.value for r in evidence for f in r.facts if f.label.startswith("Strongest rival")), "")
    # Weak models like to guess here, and a wrong rival would lead to a wrong price strategy.
    if rival and rival.split(" with ")[0] not in plan.market:
        problems.append(f"The market section must name the strongest rival from the facts: {rival}.")
    return problems


async def run_crew(
    llm: BaseLLM,
    toolbox: Toolbox,
    request: PlanRequest,
    evidence: list[ToolResult],
    *,
    product: str,
    start: date,
    with_tools: bool = True,
) -> ExportPlan:
    loop = asyncio.get_running_loop()
    seen = list(evidence)
    offered = toolbox.functions() if with_tools else []
    tools = {function.__name__: _shared(function, loop, seen) for function in offered}

    def check(output: Any) -> tuple[bool, Any]:
        if not isinstance(output.pydantic, ExportPlan):
            return False, "Return the complete plan in the requested structure."
        problems = check_plan(output.pydantic, seen, request)
        return (False, " ".join(problems)) if problems else (True, output)

    crew = build_crew(llm, tools, check)
    inputs = {
        "facts": "\n\n".join(result.as_text() for result in evidence),
        "product": f"{product} (HS {request.product_code})",
        "destination": request.destination,
        "start": f"{start:%B %Y}",
        "today": f"{date.today():%d %B %Y}",
    }
    plan = getattr(await asyncio.to_thread(crew.kickoff, inputs), "pydantic", None)
    if not isinstance(plan, ExportPlan):
        raise RuntimeError("The crew did not return a plan.")
    return plan
