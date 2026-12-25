from typing import Literal

from pydantic import BaseModel, Field

from app.sources.types import RetrievalMode, SourceEvent, SourceKind

Route = Literal["general", "profile", "github", "combined"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    # Answers have no limit of their own, so earlier ones may be long. They are
    # shortened before they go to the model.
    content: str = Field(min_length=1, max_length=20_000)


class RouteDecision(BaseModel):
    route: Route
    retrieval_mode: RetrievalMode = "focused"
    search_query: str = Field(
        default="",
        description=(
            "The latest question as one complete English question that makes sense "
            "without the conversation. Used to search the notes about Filip."
        ),
    )


class SourceInfo(BaseModel):
    kind: SourceKind
    label: str


class AssistantAnswer(BaseModel):
    reply: str
    sources: list[SourceInfo] = Field(default_factory=list)


class RouteEvent(BaseModel):
    type: Literal["route"] = "route"
    route: Route


StepEvent = RouteEvent | SourceEvent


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
            "True only when information from the supplied GitHub overview or a "
            "GitHub tool result contributes to the answer."
        )
    )


class AgentConfigurationError(RuntimeError):
    """Raised when the language model is not configured."""


class AnswerTimeoutError(TimeoutError):
    """Raised when the whole answer takes longer than its limit."""


def is_quota_error(error: Exception) -> bool:
    return "RESOURCE_EXHAUSTED" in str(error)
