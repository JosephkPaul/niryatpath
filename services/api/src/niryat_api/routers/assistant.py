"""The chat endpoints. Answers are streamed as server-sent events."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from niryat_api.assistant.schemas import AnswerDetails
from niryat_api.assistant.service import Assistant, Question, Run
from niryat_api.database.models import ChatMessage
from niryat_api.deps import AskingUserDep, SessionDep, UserDep

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_assistant(request: Request) -> Assistant:
    assistant: Assistant = request.app.state.assistant
    return assistant


AssistantDep = Annotated[Assistant, Depends(get_assistant)]


class Decision(BaseModel):
    approved: bool


class Feedback(BaseModel):
    rating: Literal[-1, 1]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class ConversationInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    updated_at: datetime


class MessageInfo(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    text: str
    details: AnswerDetails | None = Field(description="Only for answers")
    spoken: bool = Field(default=False, description="The user dictated the message")
    document: str = Field(default="", description="Name of the file that the user showed")
    rating: int | None
    created_at: datetime

    @classmethod
    def of(cls, message: ChatMessage) -> MessageInfo:
        """The database keeps the notes about a message of the user and the parts of an answer in the same column."""
        is_answer = message.role == "assistant"
        notes = {} if is_answer else message.details
        return cls.model_validate(
            {
                "id": message.id,
                "role": message.role,
                "text": message.text,
                "details": message.details if is_answer else None,
                "spoken": notes.get("spoken", False),
                "document": notes.get("document", ""),
                "rating": message.rating,
                "created_at": message.created_at,
            }
        )


async def _prepared_question(body: Question, user: AskingUserDep, assistant: AssistantDep) -> Run:
    """Runs before the stream starts, so that limits and wrong ids become normal HTTP errors."""
    return await assistant.prepare_question(user, body)


async def _prepared_decision(
    conversation_id: uuid.UUID, body: Decision, user: UserDep, assistant: AssistantDep
) -> Run:
    return await assistant.prepare_decision(user, conversation_id, approved=body.approved)


@router.post("/ask", response_class=EventSourceResponse)
async def ask(
    run: Annotated[Run, Depends(_prepared_question)], assistant: AssistantDep
) -> AsyncIterator[ServerSentEvent]:
    """Events: step, case, result, token, restart, notice, approval, error, and at the end the complete answer."""
    async for event in assistant.stream(run):
        yield ServerSentEvent(event=event.event, data=event.data)


@router.post("/conversations/{conversation_id}/decision", response_class=EventSourceResponse)
async def decide(
    run: Annotated[Run, Depends(_prepared_decision)], assistant: AssistantDep
) -> AsyncIterator[ServerSentEvent]:
    """Approve or reject the document that the assistant prepared."""
    async for event in assistant.stream(run):
        yield ServerSentEvent(event=event.event, data=event.data)


@router.get("/conversations")
async def conversations(
    user: UserDep, session: SessionDep, assistant: AssistantDep
) -> list[ConversationInfo]:
    return [ConversationInfo.model_validate(row) for row in await assistant.conversations(session, user)]


@router.get("/conversations/{conversation_id}")
async def messages(
    conversation_id: uuid.UUID, user: UserDep, session: SessionDep, assistant: AssistantDep
) -> list[MessageInfo]:
    return [MessageInfo.of(row) for row in await assistant.messages(session, user, conversation_id)]


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID, user: UserDep, session: SessionDep, assistant: AssistantDep
) -> None:
    await assistant.delete(session, user, conversation_id)


@router.put("/messages/{message_id}/feedback", status_code=204)
async def rate_answer(
    message_id: uuid.UUID, body: Feedback, user: UserDep, session: SessionDep, assistant: AssistantDep
) -> None:
    await assistant.rate(session, user, message_id, body.rating, body.comment)
