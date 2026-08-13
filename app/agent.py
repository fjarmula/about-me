import asyncio
import logging
from functools import lru_cache

from langchain.agents import create_agent
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core import config
from app.custom_types import (
    AssistantAnswer,
    ChatMessage,
    GroundedAnswer,
    RetrievalMode,
    RouteDecision,
    SourceInfo,
)
from app.github_mcp import get_github_tools
from app.routing import classify_question
from app.vector_db import retrieve_context

SYSTEM_PROMPT = (config.PROJECT_ROOT / "prompts" / "SYSTEM_PROMPT.md").read_text(
    encoding="utf-8"
)
logger = logging.getLogger(__name__)


class AgentConfigurationError(RuntimeError):
    """Raised when the language model is not configured."""


@lru_cache
def get_model() -> ChatGoogleGenerativeAI:
    if not config.GEMINI_API_KEY:
        raise AgentConfigurationError("Set GEMINI_API_KEY in .env to enable chat.")
    return ChatGoogleGenerativeAI(
        model=config.GEMINI_MODEL,
        api_key=config.GEMINI_API_KEY,
        max_retries=1,
    )


@lru_cache
def get_router_model() -> ChatGoogleGenerativeAI:
    if not config.GEMINI_API_KEY:
        raise AgentConfigurationError("Set GEMINI_API_KEY in .env to enable chat.")
    return ChatGoogleGenerativeAI(
        model=config.GEMINI_ROUTER_MODEL,
        api_key=config.GEMINI_API_KEY,
        max_retries=1,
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
    retrieval_mode: RetrievalMode,
) -> list[dict[str, str]]:
    context = format_context(documents)
    if context:
        broad_instruction = (
            "This is a broad question. Before answering, scan every context chunk "
            "for relevant category members, including items mentioned indirectly.\n\n"
            if retrieval_mode == "broad"
            else ""
        )
        content = (
            f"{broad_instruction}Document context:\n{context}\n\nQuestion:\n{question}"
        )
    else:
        content = question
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


async def retrieve_documents(
    message: str,
    mode: RetrievalMode,
) -> list[Document]:
    try:
        return await asyncio.to_thread(retrieve_context, message, mode)
    except Exception:
        logger.exception("Could not retrieve document context")
        return []


async def select_sources(
    decision: RouteDecision,
    message: str,
) -> tuple[list[Document], list[BaseTool]]:
    if decision.route == "profile":
        return await retrieve_documents(message, decision.retrieval_mode), []
    if decision.route == "github":
        return [], await get_github_tools()
    if decision.route == "combined":
        documents, tools = await asyncio.gather(
            retrieve_documents(message, decision.retrieval_mode),
            get_github_tools(),
        )
        return documents, tools
    return [], []


async def run_agent(
    message: str,
    history: list[ChatMessage] | None = None,
) -> AssistantAnswer:
    conversation = history or []
    model = get_model()
    decision = await classify_question(get_router_model(), message, conversation)
    documents, tools = await select_sources(decision, message)
    messages = build_messages(
        message,
        conversation,
        documents,
        decision.retrieval_mode,
    )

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
