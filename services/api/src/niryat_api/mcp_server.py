"""NiryatPath as an MCP server, so that Claude Desktop, an IDE or another agent can use the same tools.

Run it with ``niryat mcp`` (standard input and output) or call ``/mcp`` of the API (streamable HTTP).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from niryat_api.assistant.toolbox import Toolbox
from niryat_api.services import Services

INSTRUCTIONS = """\
Tools for Indian businesses that export to the EU under the India-EU Free Trade Agreement (signed on 16 December 2026,
not in force yet). Start with find_product to get an HS code. Results are estimates until customs confirms them.
"""


def create_mcp(services: Services) -> FastMCP:
    settings = services.settings
    hosts = [host for host in settings.allowed_hosts.split(",") if host]
    server = FastMCP(
        "NiryatPath",
        instructions=INSTRUCTIONS,
        streamable_http_path="/",
        stateless_http=True,  # any instance can answer any request, which is what a serverless host needs
        json_response=True,
        # Browsers must not reach a local server through a foreign domain name (DNS rebinding).
        transport_security=TransportSecuritySettings(
            allowed_hosts=["127.0.0.1:*", "localhost:*", *hosts],
            allowed_origins=[
                "http://127.0.0.1:*",
                "http://localhost:*",
                *(f"https://{host}" for host in hosts),
            ],
        ),
    )
    for function in Toolbox(services).functions():
        server.add_tool(function, annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))

    @server.resource("niryat://notes/{passage_id}", mime_type="text/markdown")
    async def note(passage_id: str) -> str:
        """One checked note with its official sources. The ids come from search_notes."""
        passage = services.knowledge.get(passage_id.replace("~", "#"))
        if passage is None:
            raise ValueError(f"There is no note {passage_id}.")
        links = "\n".join(f"- [{source['label']}]({source['url']})" for source in passage.sources)
        return f"# {passage.title}\n\n## {passage.heading}\n\n{passage.text}\n\nSources:\n{links}"

    @server.prompt()
    def export_check(product: str) -> str:
        """A complete check of one product before a business owner invests in the EU market."""
        return (
            f"I sell {product} from India. Find the HS code. Then tell me, with numbers from the tools: the EU duty today and"
            " under the agreement, the origin rule in plain words, the EU rules I must meet, and how strong India is in"
            " this market. End with the three most useful next steps."
        )

    return server


Scope = MutableMapping[str, Any]
Channel = Callable[..., Awaitable[Any]]


class McpEndpoint:
    """Mounted when the app is created, connected when the app has started."""

    def __init__(self) -> None:
        self.app: Callable[[Scope, Channel, Channel], Awaitable[None]] | None = None

    @asynccontextmanager
    async def serve(self, services: Services) -> AsyncIterator[None]:
        server = create_mcp(services)
        self.app = server.streamable_http_app()
        async with server.session_manager.run():
            yield

    async def __call__(self, scope: Scope, receive: Channel, send: Channel) -> None:
        if self.app is None:
            raise RuntimeError("The MCP server has not started.")
        await self.app(scope, receive, send)
