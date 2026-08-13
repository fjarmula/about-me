from typing import Literal

from pydantic import BaseModel, Field

RetrievalMode = Literal["focused", "broad"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


class RouteDecision(BaseModel):
    route: Literal["general", "profile", "github", "combined"]
    retrieval_mode: RetrievalMode = "focused"


class SourceInfo(BaseModel):
    kind: Literal["documents", "github"]
    label: str


class ChatResponse(BaseModel):
    reply: str
    reply_html: str
    sources: list[SourceInfo]


class AssistantAnswer(BaseModel):
    reply: str
    sources: list[SourceInfo] = Field(default_factory=list)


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
