"""The chat endpoints. Answers are streamed as server-sent events."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from niryat_api.assistant.case import CaseFacts, Topic
from niryat_api.assistant.guard import MAX_QUESTION
from niryat_api.assistant.schemas import AnswerDetails
from niryat_api.assistant.service import Assistant, Run
from niryat_api.deps import SessionDep, UserDep
from niryat_api.language import Language

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_assistant(request: Request) -> Assistant:
    assistant: Assistant = request.app.state.assistant
    return assistant


AssistantDep = Annotated[Assistant, Depends(get_assistant)]


class Question(BaseModel):
    """What the user said, tapped or showed. Words and facts can come together or alone."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_QUESTION)] = ""
    language: Language = Field(
        default="en", description="Of the app. The script of the question wins over it"
    )
    facts: CaseFacts | None = Field(
        default=None, description="From a tap on an answer, or from a document that the user confirmed"
    )
    topic: Topic | None = Field(default=None, description="From a tap on a suggestion")
    spoken: bool = Field(default=False, description="The question was dictated")
    document: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = Field(
        default="", description="Name of the file that the facts come from"
    )
    conversation_id: uuid.UUID | None = None
    product_code: str = Field(default="", pattern=r"^(\d{6,10})?$", description="Product page the user is on")

    @model_validator(mode="after")
    def _says_something(self) -> Question:
        if len(self.question) < 2 and self.facts is None and self.topic is None:
            raise ValueError("Say, tap or show something.")
        return self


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
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant"]
    text: str
    #: The database stores {} for messages of the user.
    details: Annotated[AnswerDetails | None, BeforeValidator(lambda details: details or None)]
    spoken: bool = False
    document: str = Field(default="", description="Name of the file that the user showed")
    rating: int | None
    created_at: datetime


async def _prepared_question(body: Question, user: UserDep, assistant: AssistantDep) -> Run:
    """Runs before the stream starts, so that limits and wrong ids become normal HTTP errors."""
    return await assistant.prepare_question(user, body.question, body.conversation_id, body.product_code)


async def _prepared_decision(
    conversation_id: uuid.UUID, body: Decision, user: UserDep, assistant: AssistantDep
) -> Run:
    return await assistant.prepare_decision(user, conversation_id, approved=body.approved)


@router.post("/ask", response_class=EventSourceResponse)
async def ask(
    run: Annotated[Run, Depends(_prepared_question)], assistant: AssistantDep
) -> AsyncIterator[ServerSentEvent]:
    """Events: status, token, restart, notice, approval, error, and at the end answer with the checked text."""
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
    return [
        MessageInfo.model_validate(row) for row in await assistant.messages(session, user, conversation_id)
    ]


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
