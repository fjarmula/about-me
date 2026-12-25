import asyncio
import logging
from collections.abc import AsyncGenerator
from typing import NamedTuple

from langchain.agents import create_agent
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.assistant.models import get_model, get_router_model
from app.assistant.prompts import build_messages, get_system_prompt
from app.assistant.routing import classify_question
from app.assistant.steps import GitHubReadingReporter, Report, ignore_step
from app.assistant.types import (
    AnswerTimeoutError,
    AssistantAnswer,
    ChatMessage,
    GroundedAnswer,
    RouteDecision,
    RouteEvent,
    SourceInfo,
    StepEvent,
    is_quota_error,
)
from app.core import config
from app.sources.documents import read_documents
from app.sources.github import GitHubConnection, get_github_tools
from app.sources.projects import read_projects

logger = logging.getLogger(__name__)


async def answer_from_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
    tools: list[BaseTool],
    report: Report = ignore_step,
) -> tuple[GroundedAnswer, bool]:
    reporter = GitHubReadingReporter(report)
    try:
        result = await create_agent(
            model,
            tools,
            system_prompt=get_system_prompt(),
            response_format=GroundedAnswer,
        ).ainvoke(
            {"messages": messages},
            config={"callbacks": [reporter]},
        )
    finally:
        reporter.close()
    names = {tool.name for tool in tools}
    github_was_read = any(
        getattr(message, "type", None) == "tool"
        and message.name in names
        and message.status != "error"
        for message in result["messages"]
    )
    return result["structured_response"], github_was_read


async def answer_without_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
) -> GroundedAnswer:
    structured_model = model.with_structured_output(GroundedAnswer)
    return await structured_model.ainvoke(
        [SystemMessage(get_system_prompt()), *messages]
    )


class SelectedSources(NamedTuple):
    """What the route asks for. None stands for a source that could not be read."""

    documents: list[Document] | None
    projects: str | None
    tools: list[BaseTool] | None

    @property
    def unavailable(self) -> tuple[str, ...]:
        names = ["Filip's documents"] if self.documents is None else []
        if self.tools is None:
            names.append(
                "The rest of GitHub (code, files and older commits)"
                if self.projects
                else "GitHub"
            )
        return tuple(names)


async def select_sources(
    decision: RouteDecision,
    message: str,
    conversation: list[ChatMessage],
    connection: GitHubConnection,
    report: Report = ignore_step,
) -> SelectedSources:
    """Read what the route asks for, everything at the same time."""

    async def documents() -> list[Document] | None:
        if decision.route == "github":
            return []
        # The router's question carries what a follow-up leaves unsaid.
        query = decision.search_query.strip() or message
        return await read_documents(query, decision.retrieval_mode, report)

    if decision.route == "general":
        return SelectedSources([], "", [])
    if decision.route == "profile":
        return SelectedSources(await documents(), "", [])
    earlier = [item.content for item in conversation]
    return SelectedSources(
        *await asyncio.gather(
            documents(),
            read_projects(message, earlier, report),
            get_github_tools(connection),
        )
    )


async def choose_route(
    message: str,
    history: list[ChatMessage],
) -> RouteDecision:
    """Ask the router, and read both sources when it cannot decide in time."""
    router = get_router_model()
    try:
        async with asyncio.timeout(config.ROUTER_TIMEOUT):
            decision = await classify_question(router, message, history)
        if decision is None:
            raise ValueError("The router returned no decision.")
    except Exception as exc:
        if is_quota_error(exc):
            raise
        logger.exception("Could not classify the question")
        return RouteDecision(route="combined")
    return decision


async def run_agent(
    message: str,
    history: list[ChatMessage] | None = None,
    report: Report = ignore_step,
) -> AssistantAnswer:
    limit = asyncio.timeout(config.ANSWER_TIMEOUT)
    try:
        async with limit:
            return await answer_question(message, history or [], report)
    except Exception as exc:
        # A TimeoutError from a single call is not the limit of the whole answer.
        if limit.expired():
            raise AnswerTimeoutError("The answer took too long.") from exc
        raise


async def answer_question(
    message: str,
    conversation: list[ChatMessage],
    report: Report,
) -> AssistantAnswer:
    model = get_model()
    decision = await choose_route(message, conversation)
    report(RouteEvent(route=decision.route))
    if decision.route in ("github", "combined"):
        model = get_model(config.GEMINI_PROJECT_THINKING)
    async with GitHubConnection() as connection:
        sources = await select_sources(
            decision, message, conversation, connection, report
        )
        messages = build_messages(
            message,
            conversation,
            sources.documents or [],
            decision.retrieval_mode,
            sources.unavailable,
            sources.projects or "",
        )
        github_was_read = bool(sources.projects)
        if sources.tools:
            answer, looked_up = await answer_from_github(
                model, messages, sources.tools, report
            )
            github_was_read = github_was_read or looked_up
        else:
            answer = await answer_without_github(model, messages)

    reply = answer.reply.strip()
    if not reply:
        raise RuntimeError("The model returned an empty response.")

    used: list[SourceInfo] = []
    if answer.used_documents and sources.documents:
        used.append(SourceInfo(kind="documents", label="Vector DB"))
    if answer.used_github and github_was_read:
        used.append(SourceInfo(kind="github", label="GitHub search"))

    return AssistantAnswer(reply=reply, sources=used)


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
