from typing import Annotated, Literal

from pydantic import BaseModel, Field

RetrievalMode = Literal["focused", "broad"]
Route = Literal["general", "profile", "github", "combined"]
SourceKind = Literal["documents", "github"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


class RouteDecision(BaseModel):
    route: Route
    retrieval_mode: RetrievalMode = "focused"


class SourceInfo(BaseModel):
    kind: SourceKind
    label: str


class ChatResponse(BaseModel):
    reply: str
    reply_html: str
    sources: list[SourceInfo]


class AssistantAnswer(BaseModel):
    reply: str
    sources: list[SourceInfo] = Field(default_factory=list)


class RouteEvent(BaseModel):
    type: Literal["route"] = "route"
    route: Route


class SourceEvent(BaseModel):
    type: Literal["source"] = "source"
    kind: SourceKind
    state: Literal["reading", "done"]


class AnswerEvent(ChatResponse):
    type: Literal["answer"] = "answer"


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    status: int
    detail: str


StepEvent = RouteEvent | SourceEvent
ChatEvent = Annotated[
    RouteEvent | SourceEvent | AnswerEvent | ErrorEvent,
    Field(discriminator="type"),
]


class IngestionResult(BaseModel):
    files: int
    source_documents: int
    chunks: int


class GroundedAnswer(BaseModel):
    reply: str = Field(description="The Markdown answer shown to the user.")
    used_documents: bool = Field(
        description=(
            "True only when information from the supplied document context "
            "contributes to the answer."
        )
    )
    used_github: bool = Field(
        description=(
            "True only when information from a GitHub tool result contributes "
            "to the answer."
        )
    )


class AgentConfigurationError(RuntimeError):
    """Raised when the language model is not configured."""
