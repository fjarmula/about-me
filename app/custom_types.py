from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Filip Jarmula's AI Assistant"
    VERSION: str = "0.6.6"
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "models/gemini-embedding-001"
    KNOWLEDGE_DIR: str = "knowledge"
    VECTOR_DB_DIR: str = "data/qdrant"
    VECTOR_DB_COLLECTION: str = "about_me_documents"
    QDRANT_URL: str | None = None
    QDRANT_API_KEY: str | None = None
    RAG_RESULTS: int = Field(default=4, ge=1, le=10)
    VERCEL: bool = False
    GITHUB_MCP_URL: str = "https://api.githubcopilot.com/mcp/"
    GITHUB_PERSONAL_ACCESS_TOKEN: str | None = None
    GITHUB_USERNAME: str | None = "fjarmula"

    model_config = SettingsConfigDict(extra="ignore")


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("Message cannot be blank.")
        return message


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


class IngestionResult(BaseModel):
    files: int
    pages: int
    chunks: int
