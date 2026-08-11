import asyncio
from functools import lru_cache

from langchain.agents import create_agent
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core import config
from app.custom_types import AssistantAnswer, ChatMessage, GroundedAnswer, SourceInfo
from app.github_mcp import get_github_tools
from app.vector_db import retrieve_context

SYSTEM_PROMPT = (config.PROJECT_ROOT / "SYSTEM_PROMPT.md").read_text(encoding="utf-8")


class AgentConfigurationError(RuntimeError):
    """Raised when the language model is not configured."""


@lru_cache
def get_model() -> ChatGoogleGenerativeAI:
    if not config.GEMINI_API_KEY:
        raise AgentConfigurationError("Set GEMINI_API_KEY in .env to enable chat.")
    return ChatGoogleGenerativeAI(
        model=config.GEMINI_MODEL,
        api_key=config.GEMINI_API_KEY,
        temperature=0.4,
    )


def format_context(documents: list[Document]) -> str:
    def format_document(document: Document) -> str:
        page = document.metadata.get("page")
        label = "Document context" + (f", page {page}" if page else "")
        return f"[{label}]\n{document.page_content}"

    return "\n\n".join(map(format_document, documents))


def build_messages(
    question: str,
    history: list[ChatMessage],
    documents: list[Document],
) -> list[dict[str, str]]:
    context = format_context(documents)
    content = (
        f"Document context:\n{context}\n\nQuestion:\n{question}"
        if context
        else question
    )
    return [
        *(message.model_dump() for message in history),
        {"role": "user", "content": content},
    ]


def get_system_prompt() -> str:
    username = config.GITHUB_USERNAME
    return SYSTEM_PROMPT.format(github_username=username)


async def answer_from_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
    tools: list[BaseTool],
) -> tuple[GroundedAnswer, bool]:
    result = await create_agent(
        model,
        tools,
        system_prompt=get_system_prompt(),
        response_format=GroundedAnswer,
    ).ainvoke({"messages": messages})
    tool_was_called = any(
        getattr(message, "type", None) == "tool" for message in result["messages"]
    )
    return result["structured_response"], tool_was_called


async def answer_without_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
) -> GroundedAnswer:
    structured_model = model.with_structured_output(GroundedAnswer)
    return await structured_model.ainvoke(
        [SystemMessage(get_system_prompt()), *messages]
    )


async def run_agent(
    message: str,
    history: list[ChatMessage] | None = None,
) -> AssistantAnswer:
    model = get_model()
    tools, documents = await asyncio.gather(
        get_github_tools(),
        asyncio.to_thread(retrieve_context, message),
    )
    messages = build_messages(message, history or [], documents)

    if tools:
        answer, tool_was_called = await answer_from_github(model, messages, tools)
    else:
        answer = await answer_without_github(model, messages)
        tool_was_called = False

    reply = answer.reply.strip()
    if not reply:
        raise RuntimeError("The model returned an empty response.")

    sources: list[SourceInfo] = []
    if answer.used_documents and documents:
        sources.append(SourceInfo(kind="documents", label="Vector DB"))
    if answer.used_github and tool_was_called:
        sources.append(SourceInfo(kind="github", label="GitHub search"))

    return AssistantAnswer(reply=reply, sources=sources)
