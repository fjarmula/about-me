from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.assistant.types import ChatMessage, RouteEvent, SourceInfo
from app.sources.types import SourceEvent


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


class ChatResponse(BaseModel):
    reply: str
    reply_html: str
    sources: list[SourceInfo]


class AnswerEvent(ChatResponse):
    type: Literal["answer"] = "answer"


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    status: int
    detail: str


ChatEvent = Annotated[
    RouteEvent | SourceEvent | AnswerEvent | ErrorEvent,
    Field(discriminator="type"),
]
