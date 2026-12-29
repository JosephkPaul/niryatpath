"""The application: middleware, routes and, for a local installation, the web pages."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse

from niryat_api.assistant.checkpoints import open_checkpointer
from niryat_api.assistant.service import Assistant
from niryat_api.background import run_background
from niryat_api.cloud import snapstart
from niryat_api.errors import NotFound, describe_errors, install_error_handlers
from niryat_api.middleware import EdgeKeyMiddleware, RequestContextMiddleware, SecurityHeadersMiddleware
from niryat_api.observability import configure_logging
from niryat_api.routers import accounts, assistant, health, library, media, plans, portfolio, trade
from niryat_api.services import Services
from niryat_api.settings import Settings, get_settings
from niryat_api.tracing import enable_tracing

log = structlog.get_logger()


def _serve_web(app: FastAPI, dist: Path) -> None:
    """Serves the built single-page app. Unknown paths get index.html, because the router runs in the browser."""
    root = dist.resolve()

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def web(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise NotFound("There is no such endpoint.")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            forever = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(target, headers={"cache-control": forever})
        return FileResponse(root / "index.html", headers={"cache-control": "no-cache"})


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()
    configure_logging(as_json=config.log_json)
    mcp_endpoint = None
    if config.serve_mcp:
        from niryat_api.mcp_server import McpEndpoint

        mcp_endpoint = McpEndpoint()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = await Services.start(config)
        app.state.services = services
        await asyncio.to_thread(enable_tracing, config)
        worker = asyncio.create_task(run_background(services)) if config.run_worker else None
        async with AsyncExitStack() as opened:
            checkpointer = await opened.enter_async_context(open_checkpointer(config))
            if mcp_endpoint:
                await opened.enter_async_context(mcp_endpoint.serve(services))
            app.state.assistant = Assistant(services, checkpointer)
            app.state.assistant.local_model.warm_up()
            log.info(
                "ready", environment=config.environment, llm=config.llm_provider, index=config.index_backend
            )
            yield
            await app.state.assistant.local_model.close()
        if worker:
            worker.cancel()
        await services.close()

    app = FastAPI(
        title="NiryatPath API",
        version=config.version,
        description="Duty savings, origin checks and EU rules for Indian exporters under the India-EU trade agreement.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    install_error_handlers(app)
    describe_errors(app)

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
    if key := config.edge_key.get_secret_value():
        app.add_middleware(EdgeKeyMiddleware, key=key)  # added last, so it comes first

    app.include_router(health.router)
    for part in (accounts, trade, portfolio, plans, assistant, media, library):
        app.include_router(part.router, prefix="/api/v1")
    if config.environment == "cloud":
        app.include_router(
            snapstart.router
        )  # the public address only passes /api on, so nobody else reaches it
    if mcp_endpoint:
        app.mount("/mcp", mcp_endpoint)
    if config.web_dist and (config.web_dist / "index.html").exists():
        _serve_web(app, config.web_dist)
    return app
