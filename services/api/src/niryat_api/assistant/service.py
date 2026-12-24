"""Conversations: limits, storage, cost and the stream of events for the browser."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal, cast

import structlog
from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.assistant.graph import Context, State, build_graph
from niryat_api.assistant.guard import check_question
from niryat_api.assistant.planner import ModelPlanner, Planner, RulePlanner
from niryat_api.assistant.schemas import Answer, Language, Turn
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.assistant.writer import ModelWriter, TemplateWriter, Writer
from niryat_api.cloud import metrics
from niryat_api.database.models import AnswerCache, ChatMessage, Conversation, DataRelease, UsageEvent, User
from niryat_api.errors import LimitReached, NotFound, Unprocessable
from niryat_api.llm.budget import is_spent
from niryat_api.llm.provider import create_chat_model, model_name
from niryat_api.llm.usage import from_callback
from niryat_api.observability import ANSWERS, LLM_TOKENS
from niryat_api.services import Services
from niryat_api.settings import Settings

log = structlog.get_logger()
Input = State | Command[Any]
#: Lambda ends a request after 120 seconds (infra/aws/main.tf), and then the visitor gets nothing at all. But a model that
#: hangs, or tells us to come back later, can keep us waiting for minutes. So these are the seconds for the planner, and
#: for everything until the last word. After that, rules and templates answer.
PLAN_S, ANSWER_S = 25, 90


class Event(BaseModel):
    """One server-sent event.

    status: a step started. token: text while the model writes. restart: drop the text, a corrected version follows.
    notice: something the user should know. answer: the checked result, which replaces the streamed text.
    approval: the user has to decide. error: the run failed.
    """

    event: Literal["status", "token", "restart", "notice", "answer", "approval", "error"]
    data: dict[str, Any]


@dataclass(frozen=True)
class Run:
    """A question that passed all checks and is ready to be answered."""

    user_id: uuid.UUID
    conversation_id: uuid.UUID
    input: Input
    cache_key: str = ""
    #: The budget of today is spent, so no model may be used.
    is_saving: bool = False


class Assistant:
    def __init__(self, services: Services, checkpointer: BaseCheckpointSaver[Any]) -> None:
        self._services = services
        self._checkpointer = checkpointer
        self._graph = build_graph(checkpointer)
        self.planner, self.writer = self.brains(services.settings)
        self.free_brains: tuple[Planner, Writer] = RulePlanner(), TemplateWriter()
        self.toolbox = Toolbox(services)

    @staticmethod
    def brains(settings: Settings) -> tuple[Planner, Writer]:
        """Models if a provider is configured, otherwise rules and templates."""
        planner: Planner = RulePlanner()
        writer: Writer = TemplateWriter()
        if model := create_chat_model(settings, "write"):
            languages: frozenset[Language] = frozenset(
                {"en"} if settings.llm_provider == "ollama" else {"en", "hi"}
            )
            writer = ModelWriter(model, languages)
        if model := create_chat_model(settings, "plan"):
            planner = ModelPlanner(model, rules=planner, limit_s=_limit(settings, PLAN_S))
        return planner, writer

    # --- before the stream starts: every error here is a normal HTTP error -------------------------------------

    async def prepare_question(
        self, user: User, question: str, conversation_id: uuid.UUID | None, page_product: str
    ) -> Run:
        # Personal identifiers go no further than this line: not into the database, a trace or a model.
        checked = check_question(question)
        clean = checked.text
        async with self._services.database.session() as session:
            await self._check_daily_limit(session, user.id)
            history: list[Turn] = []
            if conversation_id is None:
                conversation = Conversation(user_id=user.id, title=clean[:80])
                session.add(conversation)
                await session.flush()
            else:
                conversation = await self._own(session, user.id, conversation_id)
                history = await _history(session, conversation.id)
                conversation.updated_at = datetime.now(UTC)
            session.add(ChatMessage(conversation_id=conversation.id, role="user", text=clean))
            session.add(self._usage(user.id, "question", "-"))
            cache_key = "" if history or page_product else await self._cache_key(session, clean)
            is_saving = await is_spent(self._services.settings, session)
        return Run(
            user_id=user.id,
            conversation_id=conversation.id,
            input={
                "question": clean,
                "removed": list(checked.removed),
                "history": history,
                "page_product": page_product,
            },
            cache_key=cache_key,
            is_saving=is_saving,
        )

    async def prepare_decision(self, user: User, conversation_id: uuid.UUID, *, approved: bool) -> Run:
        async with self._services.database.session() as session:
            await self._own(session, user.id, conversation_id)
            is_saving = await is_spent(self._services.settings, session)
        state = await self._graph.aget_state(self._config(conversation_id))
        if not state.interrupts:
            raise Unprocessable("There is nothing to approve in this conversation.")
        return Run(user.id, conversation_id, Command(resume={"approved": approved}), is_saving=is_saving)

    # --- the stream --------------------------------------------------------------------------------------------

    async def stream(self, run: Run) -> AsyncIterator[Event]:
        if run.cache_key and (cached := await self._cached(run.cache_key)):
            yield Event(event="answer", data=await self._store(run, cached, []))
            return
        usage = UsageMetadataCallbackHandler()
        config = self._config(run.conversation_id)
        config["callbacks"] = [usage]
        planner, writer = self.free_brains if run.is_saving else (self.planner, self.writer)
        limit = _limit(self._services.settings, ANSWER_S)
        context = Context(
            services=self._services,
            toolbox=self.toolbox,
            planner=planner,
            writer=writer,
            user_id=str(run.user_id),
            deadline=limit and asyncio.get_running_loop().time() + limit,
        )
        started = time.perf_counter()
        approval: Event | None = None
        try:
            # "exit" writes one checkpoint per question instead of one per step, which matters for a paid database.
            async for mode, chunk in self._graph.astream(
                run.input, config, context=context, stream_mode=["custom", "updates"], durability="exit"
            ):
                if mode == "custom":
                    yield Event.model_validate(chunk)
                elif interrupts := cast(dict[str, Any], chunk).get("__interrupt__"):
                    approval = Event(
                        event="approval",
                        data={"conversation_id": str(run.conversation_id), **interrupts[0].value},
                    )
            if approval:  # only now is the state stored. Before, a quick decision finds nothing to approve
                yield approval
                return
            state = await self._graph.aget_state(config)
            answer = Answer.model_validate(state.values["answer"])
            used = from_callback(usage.usage_metadata)
            stored = await self._store(run, answer, used)
        except Exception:  # the stream has already started, so the error has to travel inside it
            log.exception("assistant_failed", conversation=str(run.conversation_id))
            self._report(FailedAnswers=1)
            yield Event(event="error", data={"detail": "Something went wrong. Please ask again."})
            return
        yield Event(event="answer", data=stored)
        self._report(
            Answers=1,
            # "fallback": the model was out of reach, or its text did not pass the checks. So a template answered.
            FailedAnswers=int(answer.outcome == "fallback"),
            AnswerSeconds=round(time.perf_counter() - started, 3),
            ModelCostUsd=float(sum(call.cost_usd for call in used)),
        )

    def _report(self, **values: float) -> None:
        if self._services.settings.environment == "cloud":
            metrics.emit("cloud", **values)

    # --- storage -----------------------------------------------------------------------------------------------

    async def conversations(self, session: AsyncSession, user: User) -> list[Conversation]:
        query = (
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc())
        )
        return list(await session.scalars(query.limit(50)))

    async def messages(
        self, session: AsyncSession, user: User, conversation_id: uuid.UUID
    ) -> list[ChatMessage]:
        await self._own(session, user.id, conversation_id)
        query = select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
        return list(await session.scalars(query.order_by(ChatMessage.created_at)))

    async def delete(self, session: AsyncSession, user: User, conversation_id: uuid.UUID) -> None:
        await session.delete(await self._own(session, user.id, conversation_id))
        await self._checkpointer.adelete_thread(str(conversation_id))

    async def forget(self, session: AsyncSession, user: User) -> None:
        """Deletes the states of all conversations. Call it before the account goes, because later nobody finds them."""
        own = select(Conversation.id).where(Conversation.user_id == user.id)
        for conversation_id in await session.scalars(own):
            await self._checkpointer.adelete_thread(str(conversation_id))

    async def rate(
        self, session: AsyncSession, user: User, message_id: uuid.UUID, rating: int, comment: str
    ) -> None:
        message = await session.get(ChatMessage, message_id)
        if message is None or message.role != "assistant":
            raise NotFound("This answer does not exist.")
        await self._own(session, user.id, message.conversation_id)
        message.rating, message.comment = rating, comment or None

    @staticmethod
    async def _own(session: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
        conversation = await session.get(Conversation, conversation_id)
        if conversation is None or conversation.user_id != user_id:
            raise NotFound("This conversation does not exist.")
        return conversation

    async def _store(self, run: Run, answer: Answer, usage: Sequence[Any]) -> dict[str, Any]:
        details = answer.model_dump(mode="json", exclude={"text"})
        async with self._services.database.session() as session:
            message = ChatMessage(
                conversation_id=run.conversation_id, role="assistant", text=answer.text, details=details
            )
            session.add(message)
            for used in usage:
                event = self._usage(run.user_id, "model_call", used.model)
                event.input_tokens, event.output_tokens = used.input_tokens, used.output_tokens
                event.cost_usd = float(used.cost_usd)
                session.add(event)
                LLM_TOKENS.labels(used.model, "input").inc(used.input_tokens)
                LLM_TOKENS.labels(used.model, "output").inc(used.output_tokens)
            # Tools only read public data, so the first answer of a conversation is the same for everybody.
            is_shareable = answer.outcome in ("answered", "clarify") and "statement" not in answer.topics
            may_share = run.cache_key and is_shareable and not run.is_saving
            if may_share:
                # Several people may ask the same new question at the same moment. The first answer stays.
                dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
                shared = dialect.insert(AnswerCache).values(
                    key=run.cache_key, answer=answer.model_dump(mode="json")
                )
                await session.execute(shared.on_conflict_do_nothing())
        ANSWERS.labels("+".join(answer.topics) or "none", answer.outcome).inc()
        return {
            "conversation_id": str(run.conversation_id),
            "message_id": str(message.id),
            **answer.model_dump(mode="json"),
        }

    @staticmethod
    def _usage(user_id: uuid.UUID, kind: str, model: str) -> UsageEvent:
        return UsageEvent(user_id=user_id, day=datetime.now(UTC).date(), kind=kind, model=model)

    async def _check_daily_limit(self, session: AsyncSession, user_id: uuid.UUID) -> None:
        limit = self._services.settings.daily_question_limit
        asked = await session.scalar(
            select(func.count())
            .select_from(UsageEvent)
            .where(
                UsageEvent.user_id == user_id,
                UsageEvent.day == datetime.now(UTC).date(),
                UsageEvent.kind == "question",
            )
        )
        if (asked or 0) >= limit:
            raise LimitReached(
                f"You have used your {limit} questions for today. The calculators stay available."
            )

    @staticmethod
    def _config(conversation_id: uuid.UUID) -> RunnableConfig:
        return {"configurable": {"thread_id": str(conversation_id)}, "recursion_limit": 30}

    # --- shared answers -----------------------------------------------------------------------------------------

    async def _cache_key(self, session: AsyncSession, question: str) -> str:
        """Changes with the wording, the model, the data, the program and the day (rules can start overnight)."""
        # Capitals, spaces and the marks at the end do not matter. All other signs do: "€5,000" is not "₹5,000" or "€5.000".
        words = " ".join(question.lower().split()).rstrip(" ?!.।")
        releases = await session.execute(
            select(DataRelease.name, DataRelease.version).order_by(DataRelease.name)
        )
        settings = self._services.settings
        program = settings.release or source_fingerprint()
        today = datetime.now(UTC).date().isoformat()
        parts = [words, model_name(settings), [list(release) for release in releases], program, today]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    async def _cached(self, key: str) -> Answer | None:
        async with self._services.database.session() as session:
            row = await session.get(AnswerCache, key)
            if row is None:
                return None
            row.hits += 1
            return Answer.model_validate(row.answer)


def _limit(settings: Settings, seconds: float) -> float | None:
    """A model on a laptop may need minutes, and nobody ends the request there. So it gets no limit."""
    return None if settings.llm_provider == "ollama" else seconds


@cache
def source_fingerprint() -> str:
    """Changes with every line of code, so that a developer never sees the answer of an older program."""
    digest = hashlib.sha256()
    for package in ("niryat_api", "tradecore"):
        for path in sorted(Path(str(files(package))).rglob("*.py")):
            digest.update(path.read_bytes())
    return digest.hexdigest()


async def _history(session: AsyncSession, conversation_id: uuid.UUID) -> list[Turn]:
    query = select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
    rows = list(await session.scalars(query.order_by(ChatMessage.created_at.desc()).limit(6)))
    return [{"role": cast(Any, row.role), "text": row.text} for row in reversed(rows)]
