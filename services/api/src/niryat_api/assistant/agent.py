"""The same tools in a free agent loop: the model decides which tool to call next.

The web app uses the fixed workflow in ``graph.py``, because its steps are known, cheap and easy to test. An agent
earns its extra cost when the steps are not known in advance, for example "compare three of my products and tell me
which one to export first". It needs a model that can call tools.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, get_type_hints

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, PIIMiddleware, ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from niryat_api.assistant.guard import check_answer, check_question
from niryat_api.assistant.prompts import AGENT
from niryat_api.assistant.schemas import Fact, ToolResult
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.errors import AppError

ToolFunction = Callable[..., Awaitable[ToolResult]]


def as_langchain_tool(function: ToolFunction) -> StructuredTool:
    """The model reads the short text. The complete result travels next to it as an artifact."""

    async def run(**arguments: Any) -> tuple[str, dict[str, Any]]:
        try:
            result = await function(**arguments)
        except AppError as error:  # tell the model what was wrong, so that it can correct its call
            return f"Error: {error.detail}", {}
        return result.as_text(), result.model_dump(mode="json")

    # LangChain builds the input schema from the signature, so the wrapper borrows the one of the real function.
    run.__signature__ = inspect.signature(function, eval_str=True)  # type: ignore[attr-defined]
    run.__annotations__ = get_type_hints(function, include_extras=True)
    return StructuredTool.from_function(
        coroutine=run,
        name=function.__name__,
        description=inspect.getdoc(function) or "",
        response_format="content_and_artifact",
    )


class AgentAnswer(BaseModel):
    text: str
    tools_used: list[str]
    checks: list[str]


def build_agent(model: BaseChatModel, tools: Sequence[BaseTool]) -> Any:
    """The limits stop a confused model before it becomes expensive."""
    middleware: list[Any] = [
        ModelCallLimitMiddleware(run_limit=8),
        ToolCallLimitMiddleware(run_limit=12),
        PIIMiddleware("credit_card", strategy="redact"),
        PIIMiddleware("email", strategy="redact"),
    ]
    return create_agent(model, list(tools), system_prompt=AGENT, middleware=middleware)


async def ask_agent(model: BaseChatModel, tools: Sequence[BaseTool], question: str) -> AgentAnswer:
    checked = check_question(question)
    if checked.is_attack:
        return AgentAnswer(
            text="I can only help with exporting to the EU.", tools_used=[], checks=["blocked"]
        )
    state = await build_agent(model, tools).ainvoke({"messages": [("user", checked.text)]})
    messages = state["messages"]
    answers = [message.text for message in messages if isinstance(message, AIMessage) and message.text]
    seen = [message for message in messages if isinstance(message, ToolMessage)]
    evidence = [
        ToolResult(tool=str(m.name), title="", facts=[Fact(label="result", value=str(m.text))]) for m in seen
    ]
    text = answers[-1] if answers else "I could not find an answer."
    return AgentAnswer(
        text=text,
        tools_used=[str(message.name) for message in seen],
        checks=check_answer(
            text, question=checked.text, results=evidence, sources=[], language=checked.language
        ),
    )


def toolbox_tools(toolbox: Toolbox) -> list[BaseTool]:
    return [as_langchain_tool(function) for function in toolbox.functions()]


async def mcp_tools(command: str, arguments: Sequence[str]) -> list[BaseTool]:
    """The same tools, discovered at run time from an MCP server over standard input and output."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(
        {"niryatpath": {"transport": "stdio", "command": command, "args": list(arguments)}}
    )
    return await client.get_tools()
