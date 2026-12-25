import asyncio
import logging
from collections.abc import AsyncGenerator, Callable
from functools import lru_cache
from typing import Any

from langchain.agents import create_agent
from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core import config
from app.custom_types import (
    AgentConfigurationError,
    AssistantAnswer,
    ChatMessage,
    GroundedAnswer,
    RetrievalMode,
    RouteDecision,
    RouteEvent,
    SourceEvent,
    SourceInfo,
    StepEvent,
)
from app.github_mcp import get_github_tools
from app.routing import classify_question
from app.vector_db import is_vector_db_configured, retrieve_context

SYSTEM_PROMPT = (config.PROJECT_ROOT / "prompts" / "SYSTEM_PROMPT.md").read_text(
    encoding="utf-8"
)
logger = logging.getLogger(__name__)

Report = Callable[[StepEvent], None]


def ignore_step(_: StepEvent) -> None:
    """Default for callers that only need the finished answer."""


class GitHubReadingReporter(AsyncCallbackHandler):
    """Reports GitHub as being read while at least one tool call is running."""

    def __init__(self, report: Report) -> None:
        self._report = report
        self._running = 0

    async def on_tool_start(self, *_: Any, **__: Any) -> None:
        self._running += 1
        if self._running == 1:
            self._report(SourceEvent(kind="github", state="reading"))

    async def on_tool_end(self, *_: Any, **__: Any) -> None:
        self._running -= 1
        if self._running == 0:
            self._report(SourceEvent(kind="github", state="done"))

    async def on_tool_error(self, *_: Any, **__: Any) -> None:
        await self.on_tool_end()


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
    report: Report = ignore_step,
) -> tuple[GroundedAnswer, bool]:
    result = await create_agent(
        model,
        tools,
        system_prompt=get_system_prompt(),
        response_format=GroundedAnswer,
    ).ainvoke(
        {"messages": messages},
        config={"callbacks": [GitHubReadingReporter(report)]},
    )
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


async def read_documents(
    message: str,
    mode: RetrievalMode,
    report: Report,
) -> list[Document]:
    if not is_vector_db_configured():
        return []
    report(SourceEvent(kind="documents", state="reading"))
    documents = await retrieve_documents(message, mode)
    report(SourceEvent(kind="documents", state="done"))
    return documents


async def select_sources(
    decision: RouteDecision,
    message: str,
    report: Report = ignore_step,
) -> tuple[list[Document], list[BaseTool]]:
    if decision.route == "profile":
        return await read_documents(message, decision.retrieval_mode, report), []
    if decision.route == "github":
        return [], await get_github_tools()
    if decision.route == "combined":
        documents, tools = await asyncio.gather(
            read_documents(message, decision.retrieval_mode, report),
            get_github_tools(),
        )
        return documents, tools
    return [], []


async def run_agent(
    message: str,
    history: list[ChatMessage] | None = None,
    report: Report = ignore_step,
) -> AssistantAnswer:
    conversation = history or []
    model = get_model()
    decision = await classify_question(get_router_model(), message, conversation)
    report(RouteEvent(route=decision.route))
    documents, tools = await select_sources(decision, message, report)
    messages = build_messages(
        message,
        conversation,
        documents,
        decision.retrieval_mode,
    )

    if tools:
        answer, tool_was_called = await answer_from_github(
            model, messages, tools, report
        )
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


async def stream_agent(
    message: str,
    history: list[ChatMessage] | None = None,
) -> AsyncGenerator[StepEvent | AssistantAnswer]:
    """Yield each step of run_agent as it happens, then the finished answer.

    Closing the generator cancels the work that is still running.
    """
    steps: asyncio.Queue[StepEvent | None] = asyncio.Queue()
    task = asyncio.create_task(run_agent(message, history, steps.put_nowait))
    task.add_done_callback(lambda _: steps.put_nowait(None))
    try:
        while (step := await steps.get()) is not None:
            yield step
        yield await task
    finally:
        task.cancel()
