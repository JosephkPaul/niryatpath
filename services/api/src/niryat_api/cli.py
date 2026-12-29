"""Command line: ``niryat serve``, ``niryat worker``, ``niryat mcp``, ``niryat ask`` ..."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import typer

from niryat_api.observability import configure_logging
from niryat_api.services import Services
from niryat_api.settings import Settings, get_settings

app = typer.Typer(no_args_is_help=True, help="NiryatPath: AI trade copilot for Indian exporters.")


@asynccontextmanager
async def _services(settings: Settings | None = None) -> AsyncIterator[Services]:
    services = await Services.start(settings or get_settings())
    try:
        yield services
    finally:
        await services.close()


def _needs_other_loop() -> bool:
    """The PostgreSQL driver cannot use the default event loop of Windows."""
    return sys.platform == "win32" and get_settings().is_postgres


def _event_loop(use_subprocess: bool = False) -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop()


def _wait[T](work: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(work, loop_factory=_event_loop if _needs_other_loop() else None)


def _for_migrations(settings: Settings) -> Settings:
    if not settings.migration_database_url:
        return settings
    return settings.model_copy(update={"database_url": settings.migration_database_url})


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the API and, if it was built, the web app."""
    import uvicorn

    loop = "niryat_api.cli:_event_loop" if _needs_other_loop() else "auto"
    uvicorn.run("niryat_api.main:create_app", factory=True, host=host, port=port, log_config=None, loop=loop)


@app.command()
def tasks(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Answer the events of AWS Lambda: jobs from the queue and the daily run."""
    import uvicorn

    uvicorn.run("niryat_api.cloud.events:create_app", factory=True, host=host, port=port, log_config=None)


@app.command()
def prepare() -> None:
    """Create the database, load the data and build the search index. ``serve`` does the same on its first start."""
    from tradecore.library import load_documents

    from niryat_api.assistant.checkpoints import open_checkpointer
    from niryat_api.search.official import load_guides, name_official

    settings = _for_migrations(get_settings())

    async def run() -> None:
        async with _services(settings) as services, open_checkpointer(settings):
            if settings.is_postgres:
                await name_official(services.database, [*load_documents(), *load_guides()[0]])
            typer.echo("Database, data and search index are ready.")

    _wait(run())


@app.command()
def download_models() -> None:
    """Fetch the search models, so that a later start needs no internet. Used while building the container image."""
    from niryat_api.search.embedding import create_embedder
    from niryat_api.search.rerank import create_reranker

    settings = get_settings()
    create_embedder(settings).query("ready")
    create_reranker(settings)
    typer.echo(f"The models are in {settings.model_folder}.")


@app.command()
def index_library() -> None:
    """Make the search index of the official documents in the shared folder. The first time takes about ten minutes."""
    from niryat_api.search import build
    from niryat_api.search.embedding import create_embedder

    settings = get_settings()
    try:
        total, new = build.index_library(settings, create_embedder(settings))
    except FileNotFoundError as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(f"{total:,} passages can be searched, {new:,} of them are new.")


@app.command()
def load_official() -> None:
    """Load the agreement, the EU laws and our guides for the live version, where people ask them together with their PDFs."""
    from tradecore.library import load_document_passages, load_documents, why_not_searchable

    from niryat_api.database.session import Database
    from niryat_api.search.cloudflare import FILES_MODEL, CloudflareEmbedder
    from niryat_api.search.official import load_guides
    from niryat_api.search.official import load_official as load

    settings = _for_migrations(get_settings())
    if not settings.is_postgres:
        raise typer.BadParameter("Set NIRYAT_DATABASE_URL. The table exists only in PostgreSQL.")
    passages = load_document_passages(settings.shared)
    if not passages:
        raise typer.BadParameter(f"There are no passages in {settings.shared}. Run: tradecore library build")
    # All official texts are replaced, so a missing one would disappear from the live version.
    if missing := why_not_searchable(settings.shared):
        raise typer.BadParameter("\n".join(f"{document}: {reason}" for document, reason in missing.items()))

    guides, their_passages = load_guides()
    documents, everything = [*load_documents(), *guides], [*passages, *their_passages]

    async def run() -> bool:
        database = Database(settings)
        try:
            return await load(database, CloudflareEmbedder(settings, FILES_MODEL), documents, everything)
        finally:
            await database.close()

    is_new = _wait(run())
    typer.echo(f"{len(everything):,} passages {'are loaded' if is_new else 'were already there'}.")


@app.command()
def worker() -> None:
    """Run background jobs until you stop it."""
    from niryat_api.background import run_background

    configure_logging(as_json=get_settings().log_json)

    async def run() -> None:
        async with _services() as services:
            await run_background(services)

    _wait(run())


@app.command()
def watch(days: Annotated[int, typer.Option(help="How far to look back.")] = 30) -> None:
    """Look for new EU acts and official news about trade with India. The back office shows what it finds."""
    from niryat_api.watch import check_sources

    async def run() -> int:
        async with _services() as services:
            return await check_sources(services.database, days)

    typer.echo(f"{_wait(run())} new items.")


@app.command()
def mcp() -> None:
    """Run the MCP server on standard input and output, for Claude Desktop or an IDE."""
    import structlog

    from niryat_api.mcp_server import create_mcp

    # Standard output belongs to the protocol, so logs go to standard error.
    configure_logging(as_json=False)
    structlog.configure(logger_factory=structlog.PrintLoggerFactory(sys.stderr))

    async def run() -> None:
        async with _services() as services:
            await create_mcp(services).run_stdio_async()

    _wait(run())


@app.command()
def ask(
    question: str,
    agent: Annotated[
        bool, typer.Option(help="Let the model choose the tools (needs a model that can)")
    ] = False,
    over_mcp: Annotated[bool, typer.Option(help="With --agent: get the tools from the MCP server")] = False,
) -> None:
    """Ask the assistant from the command line."""

    async def run() -> None:
        from niryat_api.assistant.agent import ask_agent, mcp_tools, toolbox_tools
        from niryat_api.assistant.graph import Context, build_graph
        from niryat_api.assistant.schemas import Answer
        from niryat_api.assistant.service import Assistant
        from niryat_api.assistant.toolbox import Toolbox
        from niryat_api.llm.provider import create_chat_model

        async with _services() as services:
            if agent:
                model = create_chat_model(services.settings)
                if model is None:
                    raise typer.BadParameter(
                        "Set NIRYAT_LLM_PROVIDER to a provider with a tool-calling model."
                    )
                tools = (
                    await mcp_tools(sys.executable, ["-m", "niryat_api.cli", "mcp"])
                    if over_mcp
                    else toolbox_tools(Toolbox(services))
                )
                result = await ask_agent(model, tools, question)
                typer.echo(
                    f"{result.text}\n\nTools: {', '.join(result.tools_used)}\nChecks: {result.checks or 'passed'}"
                )
                return
            planner, writer = Assistant.brains(services.settings)
            context = Context(services=services, toolbox=Toolbox(services), planner=planner, writer=writer)
            state = await build_graph().ainvoke({"question": question}, context=context)
            answer = Answer.model_validate(state["answer"])
            for line in answer.steps:
                typer.echo(f"- {line.text.to(answer.language)}")
            typer.echo(f"\n{answer.text}")
            if answer.question:
                choices = " / ".join(choice.label.to(answer.language) for choice in answer.question.choices)
                typer.echo(f"\n{answer.question.text.to(answer.language)} {choices}".rstrip())
            for source in answer.sources:
                typer.echo(f"[{source.number}] {source.title}: {source.heading} ({source.url})")

    _wait(run())


@app.command()
def evaluate(
    questions: Path = Path("evals/questions.yaml"),
    name: Annotated[str, typer.Option(help="Name of the report")] = "latest",
    out: Annotated[Path, typer.Option(help="Folder for the report")] = Path("evals/reports"),
    split: Annotated[str, typer.Option(help="dev, test or all")] = "all",
    with_judge: Annotated[bool, typer.Option("--judge", help="Let a model check every answer")] = False,
    gate: Annotated[Path | None, typer.Option(help="Fail when a number is below this file's minimum")] = None,
    parallel: int = 1,
) -> None:
    """Ask the evaluation questions and write a report. Costs money when a paid model is configured."""
    import yaml

    from niryat_api.evaluation import report, runner
    from niryat_api.evaluation.dataset import load_questions
    from niryat_api.llm.provider import create_chat_model

    settings = get_settings()
    configure_logging(as_json=False, level=logging.WARNING)
    chosen = load_questions(questions, None if split == "all" else split)  # type: ignore[arg-type]

    def show(result: runner.Result) -> None:
        # Test questions stay anonymous. Whoever knows which one failed starts to tune for it.
        label = result.question.id if result.question.split == "dev" else "(test question)"
        typer.echo(f"{'ok  ' if result.passed else 'FAIL'} {result.seconds:6.2f} s  {label}")

    async def run() -> list[runner.Result]:
        judge_model = create_chat_model(settings, "judge") if with_judge else None
        async with _services() as services:
            return await runner.run(
                services,
                chosen,
                judge_model=judge_model,
                parallel=parallel,
                on_result=show,
            )

    results = _wait(run())
    numbers = runner.summarise(results)
    path = report.write(out, name, settings, numbers, results)
    if settings.mlflow_tracking_uri:
        report.log_to_mlflow(settings, name, numbers, out)
    typer.echo("\n".join(f"{key:24} {value:g}" for key, value in numbers.items()) + f"\n\n{path}")
    if gate and (problems := runner.below(numbers, yaml.safe_load(gate.read_text(encoding="utf-8")))):
        typer.echo("The quality gate failed:\n" + "\n".join(problems), err=True)
        raise typer.Exit(1)


@app.command()
def openapi(target: Path) -> None:
    """Write the OpenAPI description, from which the web app generates its types."""
    from niryat_api.main import create_app

    schema = create_app().openapi()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    typer.echo(f"{target}: {len(schema['paths'])} paths")


@app.command()
def staff(email: str) -> None:
    """Give an existing account access to the back office."""
    from sqlalchemy import update

    from niryat_api.database.models import User
    from niryat_api.database.session import Database

    async def run() -> int:
        database = Database(get_settings())
        async with database.session() as session:
            result = await session.execute(
                update(User).where(User.email == email.lower()).values(is_staff=True)
            )
        await database.close()
        return int(getattr(result, "rowcount", 0))

    typer.echo("Done." if _wait(run()) else "There is no account with this email.")


if __name__ == "__main__":
    app()
